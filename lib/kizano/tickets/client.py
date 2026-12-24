'''
Minimal Jira Cloud REST client built on requests.

It covers only what jira_tool needs. Issue reads, comments and transitions use REST v2, because
v2 accepts and returns wiki markup strings instead of Atlassian Document Format. Search uses
`/rest/api/3/search/jql`, because Jira Cloud removed the classic `/search` endpoints (CHANGE-2046).
'''
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

# `from kizano import getConfig` fails here: kizano/__init__.py imports this package before it
# defines getConfig(), so the name is looked up when it's called instead.
import kizano
from kizano.tickets.types import AtlassianConfig, JiraCredentials, JsonObject

log: logging.Logger = logging.getLogger(__name__)

CONFIG_SECTION: str = 'atlassian'

# Jira Cloud answers 429 when rate limited and 503 when briefly unavailable. Both carry a
# Retry-After header, so a short bounded retry recovers without failing a CI run.
RETRY_STATUSES: frozenset[int] = frozenset({429, 503})
MAX_ATTEMPTS: int = 3
MAX_RETRY_WAIT_SECONDS: float = 30.0
PAGE_SIZE: int = 100
# Long enough for an attachment upload, short enough that a hung connection can't stall a job.
DEFAULT_TIMEOUT_SECONDS: float = 60.0
# Cap on the raw response text echoed in an error, in case the body isn't Jira's JSON error.
MAX_ERROR_TEXT: int = 300


class JiraConfigError(Exception):
    '''Raised when the configuration doesn't hold the Atlassian credentials.'''


class JiraHttpError(Exception):
    '''
    Raised for a failed Jira request. Holds only the method, URL, status and Jira's error
    messages, never request headers, so printing it can't leak the Authorization header.
    status is 0 when no HTTP response arrived (DNS, TLS, timeout).
    '''

    def __init__(self, status: int, method: str, url: str, messages: list[str]) -> None:
        self.status: int = status
        self.method: str = method
        self.url: str = url
        self.messages: list[str] = messages
        super().__init__(str(self))

    def __str__(self) -> str:
        detail: str = '; '.join(self.messages) if self.messages else 'N/A'
        return f'{self.method} {self.url} returned HTTP {self.status}: {detail}'


def atlassian_config(*required: str) -> AtlassianConfig:
    '''
    The `atlassian` section of kizano.getConfig(). Raises JiraConfigError naming every required
    key that's missing and the files that can hold it.
    '''
    section: Any = kizano.getConfig().get(CONFIG_SECTION)
    # A bare `atlassian:` line parses as None; treat it as a section with every key missing.
    config: AtlassianConfig = section if isinstance(section, dict) else {}
    missing: list[str] = [f'{CONFIG_SECTION}.{key}' for key in required if not config.get(key)]
    if missing:
        files: str = ' or '.join(kizano.Config.getConfigFiles())
        raise JiraConfigError(f'missing configuration: {", ".join(missing)}; set it in {files}')
    return config


def credentials_from_config() -> JiraCredentials:
    '''Read the credentials from the config. Raises JiraConfigError naming what's missing.'''
    config: AtlassianConfig = atlassian_config('api_url', 'email', 'api_key')
    return JiraCredentials(
        api_url=config['api_url'].rstrip('/'),
        email=config['email'],
        api_key=config['api_key'],
    )


def _error_messages(response: requests.Response) -> list[str]:
    '''Pull Jira's errorMessages and per-field errors out of a failed response.'''
    try:
        body: Any = response.json()
    except ValueError:
        # Not every error body is JSON (proxies, outages); fall back to the raw text.
        log.debug('error response from %s is not JSON', response.url, exc_info=True)
        text: str = response.text.strip()
        return [text[:MAX_ERROR_TEXT]] if text else []
    if not isinstance(body, dict):
        return []
    messages: list[str] = [str(message) for message in body.get('errorMessages', [])]
    errors: Any = body.get('errors', {})
    if isinstance(errors, dict):
        messages.extend(f'{name}: {message}' for name, message in errors.items())
    return messages


class RestClient:
    '''
    Shared request, retry and error handling for Atlassian REST APIs. Subclasses set the base URL
    and how the session authenticates.
    '''

    def __init__(
        self,
        base_url: str,
        session: requests.Session | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url: str = base_url.rstrip('/')
        self.timeout: float = timeout
        # Injected so tests can skip the retry wait.
        self._sleep: Callable[[float], None] = sleep
        self.session: requests.Session = session or requests.Session()
        self.session.headers.update({'Accept': 'application/json'})

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: JsonObject | None = None,
        files: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        stream: bool = False,
    ) -> requests.Response:
        url: str = f'{self.base_url}{path}'
        for attempt in range(1, MAX_ATTEMPTS + 1):
            log.debug('%s %s (attempt %d)', method, url, attempt)
            try:
                response: requests.Response = self.session.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    files=files,
                    headers=headers,
                    stream=stream,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                log.exception('%s %s failed before a response arrived', method, url)
                raise JiraHttpError(0, method, url, [type(exc).__name__]) from None
            if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS:
                wait: float = self._retry_wait(response, attempt)
                log.warning('%s %s returned HTTP %d; retrying in %.1fs',
                            method, url, response.status_code, wait)
                self._sleep(wait)
                continue
            if response.status_code >= 400:
                raise JiraHttpError(response.status_code, method, url, _error_messages(response))
            return response
        # The loop always returns or raises; this satisfies type checkers.
        raise JiraHttpError(0, method, url, ['retries exhausted'])

    @staticmethod
    def _retry_wait(response: requests.Response, attempt: int) -> float:
        header: str | None = response.headers.get('Retry-After')
        try:
            wait: float = float(header) if header else float(2 ** attempt)
        except ValueError:
            # Retry-After may be an HTTP date instead of seconds; back off exponentially instead.
            log.warning('Retry-After %r is not a number of seconds', header, exc_info=True)
            wait = float(2 ** attempt)
        return min(max(wait, 0.0), MAX_RETRY_WAIT_SECONDS)


class JiraClient(RestClient):
    '''Authenticated client for one Jira Cloud site.'''

    def __init__(
        self,
        credentials: JiraCredentials,
        session: requests.Session | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(credentials.api_url, session, timeout, sleep)
        self.session.auth = (credentials.email, credentials.api_key)

    def field_ids_by_name(self) -> dict[str, list[str]]:
        '''
        Map each field's display name to every field ID with that name. Team-managed projects
        can each define their own field with the same name, so one name can hold several IDs.
        '''
        fields: list[JsonObject] = self._request('GET', '/rest/api/2/field').json()
        mapping: dict[str, list[str]] = {}
        for item in fields:
            mapping.setdefault(item['name'], []).append(item['id'])
        return mapping

    def get_issue(self, key: str, fields: list[str]) -> JsonObject:
        params: dict[str, Any] = {'fields': ','.join(fields)}
        return self._request('GET', f'/rest/api/2/issue/{key}', params=params).json()

    def get_comments(self, key: str) -> list[JsonObject]:
        '''Every comment on the issue, oldest first.'''
        comments: list[JsonObject] = []
        start_at: int = 0
        while True:
            params: dict[str, Any] = {
                'startAt': start_at, 'maxResults': PAGE_SIZE, 'orderBy': 'created',
            }
            page: JsonObject = self._request(
                'GET', f'/rest/api/2/issue/{key}/comment', params=params,
            ).json()
            batch: list[JsonObject] = page.get('comments', [])
            comments.extend(batch)
            start_at += len(batch)
            if not batch or start_at >= page.get('total', 0):
                return comments

    def search_jql(self, jql: str, fields: list[str]) -> list[JsonObject]:
        '''Every issue matching the JQL, following nextPageToken.'''
        issues: list[JsonObject] = []
        token: str | None = None
        while True:
            body: JsonObject = {'jql': jql, 'fields': fields, 'maxResults': PAGE_SIZE}
            if token:
                body['nextPageToken'] = token
            page: JsonObject = self._request(
                'POST', '/rest/api/3/search/jql', json_body=body,
            ).json()
            issues.extend(page.get('issues', []))
            token = page.get('nextPageToken')
            if page.get('isLast', True) or not token:
                return issues

    def get_transitions(self, key: str) -> list[JsonObject]:
        '''Transitions available to the caller now; each holds "id" and "to" (the target status).'''
        page: JsonObject = self._request('GET', f'/rest/api/2/issue/{key}/transitions').json()
        return page.get('transitions', [])

    def do_transition(self, key: str, transition_id: str) -> None:
        body: JsonObject = {'transition': {'id': transition_id}}
        self._request('POST', f'/rest/api/2/issue/{key}/transitions', json_body=body)

    def add_comment(self, key: str, body: str) -> JsonObject:
        '''Post a comment. body is wiki markup.'''
        return self._request(
            'POST', f'/rest/api/2/issue/{key}/comment', json_body={'body': body},
        ).json()

    def add_attachment(self, key: str, path: Path) -> list[JsonObject]:
        # Jira rejects attachment uploads without this header, as an XSRF guard.
        headers: dict[str, str] = {'X-Atlassian-Token': 'no-check'}
        with path.open('rb') as handle:
            files: dict[str, Any] = {'file': (path.name, handle)}
            return self._request(
                'POST', f'/rest/api/2/issue/{key}/attachments', files=files, headers=headers,
            ).json()

    def download_attachment(self, attachment_id: str, destination: Path) -> None:
        '''
        Stream an attachment's content to destination. Jira redirects to its media host;
        requests drops the Authorization header when a redirect changes hosts.
        '''
        response: requests.Response = self._request(
            'GET', f'/rest/api/2/attachment/content/{attachment_id}', stream=True,
        )
        with destination.open('wb') as handle:
            for chunk in response.iter_content(chunk_size=65536):
                handle.write(chunk)
