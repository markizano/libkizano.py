import base64
import json
from pathlib import Path

import pytest
import responses
from responses import matchers

from kizano.tickets import (
    JiraClient,
    JiraConfigError,
    JiraCredentials,
    JiraHttpError,
    JsonObject,
    credentials_from_env,
)

BASE: str = 'https://example.atlassian.net'
EMAIL: str = 'bot@asthralios.net'
CREDENTIALS: JiraCredentials = JiraCredentials(BASE, EMAIL, 'secret-token')


def make_client(waits: list[float] | None = None) -> JiraClient:
    # Records each retry wait instead of sleeping, so tests stay fast and can check the wait.
    recorded: list[float] = waits if waits is not None else []
    return JiraClient(CREDENTIALS, sleep=recorded.append)


def test_credentials_from_env_names_every_missing_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('ATLASSIAN_BASE_URL', f'{BASE}/')
    monkeypatch.delenv('ATLASSIAN_EMAIL', raising=False)
    monkeypatch.delenv('ATLASSIAN_API_KEY', raising=False)
    with pytest.raises(JiraConfigError) as caught:
        credentials_from_env()
    assert 'ATLASSIAN_EMAIL' in str(caught.value)
    assert 'ATLASSIAN_API_KEY' in str(caught.value)
    monkeypatch.setenv('ATLASSIAN_EMAIL', EMAIL)
    monkeypatch.setenv('ATLASSIAN_API_KEY', 'secret-token')
    credentials: JiraCredentials = credentials_from_env()
    assert credentials.base_url == BASE
    assert 'secret-token' not in repr(credentials)


@responses.activate
def test_http_error_holds_jira_messages_and_never_the_credentials() -> None:
    responses.get(
        f'{BASE}/rest/api/2/issue/KIZANO-1',
        status=404,
        json={'errorMessages': ['Issue does not exist'], 'errors': {'fields': 'bad'}},
    )
    with pytest.raises(JiraHttpError) as caught:
        make_client().get_issue('KIZANO-1', ['summary'])
    error: JiraHttpError = caught.value
    assert error.status == 404
    assert 'Issue does not exist' in str(error)
    assert 'fields: bad' in str(error)
    encoded: str = base64.b64encode(f'{EMAIL}:secret-token'.encode()).decode()
    for secret in ('secret-token', encoded, 'Authorization'):
        assert secret not in str(error)


@responses.activate
def test_rate_limit_is_retried() -> None:
    url: str = f'{BASE}/rest/api/2/field'
    responses.get(url, status=429, headers={'Retry-After': '1'})
    responses.get(url, json=[
        {'id': 'customfield_1', 'name': 'Agent Model'},
        {'id': 'customfield_2', 'name': 'Agent Model'},
        {'id': 'summary', 'name': 'Summary'},
    ])
    waits: list[float] = []
    mapping: dict[str, list[str]] = make_client(waits).field_ids_by_name()
    assert mapping['Agent Model'] == ['customfield_1', 'customfield_2']
    assert len(responses.calls) == 2
    assert waits == [1.0]


@responses.activate
def test_search_follows_next_page_token() -> None:
    url: str = f'{BASE}/rest/api/3/search/jql'
    responses.post(
        url,
        match=[matchers.json_params_matcher(
            {'jql': 'parent = KIZANO-1', 'fields': ['summary'], 'maxResults': 100},
        )],
        json={'issues': [{'key': 'KIZANO-2'}], 'nextPageToken': 'abc', 'isLast': False},
    )
    responses.post(
        url,
        match=[matchers.json_params_matcher({
            'jql': 'parent = KIZANO-1', 'fields': ['summary'], 'maxResults': 100,
            'nextPageToken': 'abc',
        })],
        json={'issues': [{'key': 'KIZANO-3'}], 'isLast': True},
    )
    issues: list[JsonObject] = make_client().search_jql('parent = KIZANO-1', ['summary'])
    assert [issue['key'] for issue in issues] == ['KIZANO-2', 'KIZANO-3']


@responses.activate
def test_comments_are_paged_until_total() -> None:
    url: str = f'{BASE}/rest/api/2/issue/KIZANO-1/comment'
    responses.get(
        url,
        match=[matchers.query_param_matcher(
            {'startAt': '0', 'maxResults': '100', 'orderBy': 'created'},
        )],
        json={'comments': [{'id': '1'}], 'total': 2},
    )
    responses.get(
        url,
        match=[matchers.query_param_matcher(
            {'startAt': '1', 'maxResults': '100', 'orderBy': 'created'},
        )],
        json={'comments': [{'id': '2'}], 'total': 2},
    )
    comments: list[JsonObject] = make_client().get_comments('KIZANO-1')
    assert [comment['id'] for comment in comments] == ['1', '2']


@responses.activate
def test_transition_and_comment_post_the_expected_bodies() -> None:
    responses.post(
        f'{BASE}/rest/api/2/issue/KIZANO-1/transitions',
        match=[matchers.json_params_matcher({'transition': {'id': '31'}})],
        status=204,
    )
    responses.post(
        f'{BASE}/rest/api/2/issue/KIZANO-1/comment',
        match=[matchers.json_params_matcher({'body': 'h1. Done'})],
        status=201,
        json={'id': '100'},
    )
    client: JiraClient = make_client()
    client.do_transition('KIZANO-1', '31')
    assert client.add_comment('KIZANO-1', 'h1. Done')['id'] == '100'


@responses.activate
def test_attachment_upload_and_download(tmp_path: Path) -> None:
    upload: Path = tmp_path / 'run.log'
    upload.write_text('log line\n')
    responses.post(
        f'{BASE}/rest/api/2/issue/KIZANO-1/attachments',
        match=[matchers.header_matcher({'X-Atlassian-Token': 'no-check'})],
        json=[{'id': '10', 'filename': 'run.log'}],
    )
    responses.get(f'{BASE}/rest/api/2/attachment/content/10', body=b'log line\n')
    client: JiraClient = make_client()
    created: list[JsonObject] = client.add_attachment('KIZANO-1', upload)
    assert created[0]['filename'] == 'run.log'
    destination: Path = tmp_path / 'copy.log'
    client.download_attachment('10', destination)
    assert destination.read_bytes() == b'log line\n'
    assert b'name="file"; filename="run.log"' in responses.calls[0].request.body


def test_connection_failure_becomes_status_zero() -> None:
    client: JiraClient = JiraClient(
        JiraCredentials('http://127.0.0.1:9', EMAIL, 'secret-token'),
        timeout=2.0,
    )
    with pytest.raises(JiraHttpError) as caught:
        client.get_issue('KIZANO-1', ['summary'])
    assert caught.value.status == 0
    assert 'secret-token' not in str(caught.value)
    assert json.dumps(caught.value.messages)
