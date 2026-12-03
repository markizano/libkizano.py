'''
Atlassian Administration calls that the Jira REST API doesn't cover.

Unsupported endpoint: `set_avatar` calls `admin.atlassian.com/gateway/api/users/{id}/manage/avatar`,
an internal endpoint Atlassian doesn't document or support. Service accounts have no supported way
to change their avatar (https://jira.atlassian.com/browse/JRACLOUD-97763), and this endpoint is the
workaround from https://jira.atlassian.com/browse/AX-278. It may change or disappear without
notice; when it does, this module is the only place to fix.
'''
import mimetypes
import os
from pathlib import Path
from typing import Any

import requests

from kizano.tickets.client import DEFAULT_TIMEOUT_SECONDS, JiraConfigError, RestClient

ENV_ADMIN_TOKEN: str = 'ATLASSIAN_ADMIN_TOKEN'
ADMIN_GATEWAY_URL: str = 'https://admin.atlassian.com/gateway/api'
# Avatar formats Atlassian accepts for profile pictures.
AVATAR_TYPES: frozenset[str] = frozenset({'image/png', 'image/jpeg', 'image/gif'})


def admin_token_from_env() -> str:
    '''The organization admin API key. Raises JiraConfigError when it's missing.'''
    token: str = os.environ.get(ENV_ADMIN_TOKEN, '')
    if not token:
        raise JiraConfigError(f'missing environment variables: {ENV_ADMIN_TOKEN}')
    return token


def avatar_mime_type(image: Path) -> str | None:
    '''The image's MIME type when Atlassian accepts it as an avatar, otherwise None.'''
    mime: str | None = mimetypes.guess_type(image.name)[0]
    return mime if mime in AVATAR_TYPES else None


class AdminClient(RestClient):
    '''Client for the Atlassian Administration gateway, authenticated with an admin API key.'''

    def __init__(
        self,
        token: str,
        session: requests.Session | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        super().__init__(ADMIN_GATEWAY_URL, session, timeout)
        # The admin gateway takes the organization API key as a bearer token, not Basic auth.
        self.session.headers.update({'Authorization': f'Bearer {token}'})

    def set_avatar(self, account_id: str, image: Path, mime_type: str) -> None:
        '''Upload image as the account's avatar. Unsupported endpoint; see the module docstring.'''
        with image.open('rb') as handle:
            files: dict[str, Any] = {'file': (image.name, handle, mime_type)}
            self._request('PUT', f'/users/{account_id}/manage/avatar', files=files)
