'''Shared fixtures: credentials in a config file and a mocked Jira site with one issue.'''
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import responses

from kizano import Config
from kizano.tickets import AtlassianConfig, JsonObject
from kizano.utils import write_yaml

BASE: str = 'https://example.atlassian.net'

CREDENTIALS: AtlassianConfig = {
    'email': 'bot@example.com', 'api_url': BASE, 'api_key': 'secret-token',
}

ConfigWriter = Callable[[AtlassianConfig], None]

FIELDS: list[JsonObject] = [
    {'id': 'summary', 'name': 'Summary'},
    {'id': 'customfield_10020', 'name': 'Sprint'},
    {'id': 'customfield_10217', 'name': 'Agent Model'},
    {'id': 'customfield_10218', 'name': 'Agent Effort'},
    # A second project's field with the same name, to prove lookup by name.
    {'id': 'customfield_20217', 'name': 'Agent Model'},
]

ISSUE: JsonObject = {
    'key': 'KIZANO-1',
    'fields': {
        'summary': 'Parent task',
        'status': {'name': 'In Progress'},
        'issuetype': {'name': 'Task'},
        'parent': None,
        'assignee': {'displayName': 'Mark Harris'},
        'reporter': {'displayName': 'Mark Harris'},
        'labels': ['infrastructure'],
        'description': 'h2. Goal\nShip it.',
        'issuelinks': [{
            'type': {'inward': 'is blocked by', 'outward': 'blocks'},
            'outwardIssue': {
                'key': 'KIZANO-9',
                'fields': {'summary': 'Runner image', 'status': {'name': 'To Do'}},
            },
        }],
        'attachment': [{
            'id': '10', 'filename': 'run.log', 'size': 9, 'mimeType': 'text/plain',
            'created': '2026-12-02T10:00:00.000-0600',
        }],
        'customfield_10020': [
            {'name': '2026-NOV', 'state': 'closed'},
            {'name': '2026-DEC', 'state': 'active'},
        ],
        'customfield_10217': None,
        'customfield_20217': {'value': 'Sonnet'},
        'customfield_10218': {'value': 'high'},
    },
}

SUBTASKS: list[JsonObject] = [
    {'key': 'KIZANO-2', 'fields': {
        'summary': 'First', 'status': {'name': 'Done'},
        'customfield_10217': {'value': 'Haiku'}, 'customfield_10218': None,
    }},
    {'key': 'KIZANO-3', 'fields': {
        'summary': 'Second', 'status': {'name': 'To Do'},
        'customfield_10217': None, 'customfield_10218': {'value': 'low'},
    }},
]

COMMENTS: list[JsonObject] = [{
    'author': {'displayName': 'kizano-agent'},
    'created': '2026-12-02T10:05:00.000-0600',
    'body': 'Run started.',
}]


@pytest.fixture
def base_url() -> str:
    return BASE


@pytest.fixture(autouse=True)
def write_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ConfigWriter]:
    '''
    Write the atlassian section of a temporary config file. Autouse, so no test ever reads the
    real config of the machine it runs on.
    '''
    config_file: Path = tmp_path / 'config' / 'config.yml'
    config_file.parent.mkdir()
    monkeypatch.setattr(Config, 'getConfigFiles', staticmethod(lambda: [str(config_file)]))

    def write(section: AtlassianConfig) -> None:
        write_yaml(config_file, {'atlassian': section})
        Config.clearCache()

    Config.clearCache()
    yield write
    Config.clearCache()


@pytest.fixture
def jira_config(write_config: ConfigWriter) -> None:
    '''Credentials in the config. Use it with @pytest.mark.usefixtures('jira_config').'''
    write_config(CREDENTIALS)


@pytest.fixture
def jira_site(jira_config: None) -> Iterator[responses.RequestsMock]:
    '''A mocked site that serves KIZANO-1. Tests add the write endpoints they exercise.'''
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        mock.get(f'{BASE}/rest/api/2/field', json=FIELDS)
        mock.get(f'{BASE}/rest/api/2/issue/KIZANO-1', json=ISSUE)
        mock.get(
            f'{BASE}/rest/api/2/issue/KIZANO-1/comment',
            json={'comments': COMMENTS, 'total': len(COMMENTS)},
        )
        mock.post(f'{BASE}/rest/api/3/search/jql', json={'issues': SUBTASKS, 'isLast': True})
        yield mock
