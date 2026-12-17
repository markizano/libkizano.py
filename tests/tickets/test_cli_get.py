import json

import pytest
import responses

from kizano.tickets import TicketSummary
from kizano.tickets.cli import main


def test_get_prints_the_ticket_summary(
    jira_site: responses.RequestsMock, capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(['get', 'kizano-1']) == 0
    summary: TicketSummary = json.loads(capsys.readouterr().out)
    assert summary == {
        'key': 'KIZANO-1',
        'summary': 'Parent task',
        'status': 'In Progress',
        'issue_type': 'Task',
        'parent': 'N/A',
        'sprint': '2026-DEC',
        'agent_model': 'Sonnet',
        'agent_effort': 'high',
        'assignee': 'Mark Harris',
        'reporter': 'Mark Harris',
        'labels': ['infrastructure'],
        'description': 'h2. Goal\nShip it.',
        'links': [
            {'relation': 'blocks', 'key': 'KIZANO-9', 'summary': 'Runner image', 'status': 'To Do'},
        ],
        'comments': [{
            'author': 'kizano-agent',
            'created': '2026-12-02T10:05:00.000-0600',
            'body': 'Run started.',
        }],
        'attachments': [{
            'id': '10', 'filename': 'run.log', 'size': 9, 'mime_type': 'text/plain',
            'created': '2026-12-02T10:00:00.000-0600',
        }],
        'subtasks': [
            {'key': 'KIZANO-2', 'summary': 'First', 'status': 'Done',
             'agent_model': 'Haiku', 'agent_effort': 'N/A'},
            {'key': 'KIZANO-3', 'summary': 'Second', 'status': 'To Do',
             'agent_model': 'N/A', 'agent_effort': 'low'},
        ],
    }
    search_body: dict[str, object] = json.loads(jira_site.calls[2].request.body)
    assert search_body['jql'] == 'parent = KIZANO-1 ORDER BY key ASC'


@pytest.mark.usefixtures('jira_env')
def test_get_reports_jira_errors_on_stderr(
    base_url: str, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock.get(f'{base_url}/rest/api/2/field', json=[])
        mock.get(
            f'{base_url}/rest/api/2/issue/KIZANO-404',
            status=404,
            json={'errorMessages': ['Issue does not exist']},
        )
        assert main(['get', 'KIZANO-404']) == 1
    captured: pytest.CaptureResult[str] = capsys.readouterr()
    assert captured.out == ''
    assert 'HTTP 404' in captured.err
    assert 'Issue does not exist' in captured.err
    assert 'secret-token' not in captured.err


def test_missing_credentials_exit_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ('ATLASSIAN_API_URL', 'ATLASSIAN_EMAIL', 'ATLASSIAN_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    # The site address must not stand in for the API address: a scoped token fails against it.
    monkeypatch.setenv('ATLASSIAN_BASE_URL', 'https://example.atlassian.net')
    assert main(['get', 'KIZANO-1']) == 2
    assert 'ATLASSIAN_API_URL' in capsys.readouterr().err


def test_bad_key_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        main(['get', 'not a key'])
    assert caught.value.code == 2
