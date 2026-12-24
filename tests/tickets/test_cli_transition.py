import json

import pytest
import responses
from responses import matchers

from kizano.tickets.cli import main

TRANSITIONS: dict[str, object] = {'transitions': [
    {'id': '21', 'name': 'Agent Handoff', 'to': {'name': 'Agent Ready'}},
    {'id': '31', 'name': 'Review', 'to': {'name': 'Ready for Review'}},
]}


def mock_status(mock: responses.RequestsMock, base_url: str, status: str) -> None:
    mock.get(
        f'{base_url}/rest/api/2/issue/KIZANO-1',
        match=[matchers.query_param_matcher({'fields': 'status'})],
        json={'key': 'KIZANO-1', 'fields': {'status': {'name': status}}},
    )


@pytest.mark.usefixtures('jira_config')
def test_transition_matches_the_target_status_ignoring_case(
    base_url: str, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock_status(mock, base_url, 'In Progress')
        mock.get(f'{base_url}/rest/api/2/issue/KIZANO-1/transitions', json=TRANSITIONS)
        mock.post(
            f'{base_url}/rest/api/2/issue/KIZANO-1/transitions',
            match=[matchers.json_params_matcher({'transition': {'id': '31'}})],
            status=204,
        )
        assert main(['transition', 'KIZANO-1', 'ready for review']) == 0
    assert json.loads(capsys.readouterr().out) == {
        'key': 'KIZANO-1', 'from': 'In Progress', 'to': 'Ready for Review',
    }


@pytest.mark.usefixtures('jira_config')
def test_transition_to_the_current_status_is_a_no_op(
    base_url: str, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock_status(mock, base_url, 'Needs Human')
        assert main(['transition', 'KIZANO-1', 'Needs Human']) == 0
    captured: pytest.CaptureResult[str] = capsys.readouterr()
    assert json.loads(captured.out)['to'] == 'Needs Human'
    assert 'already in Needs Human' in captured.err


@pytest.mark.usefixtures('jira_config')
def test_unavailable_transition_lists_the_reachable_statuses(
    base_url: str, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock_status(mock, base_url, 'In Progress')
        mock.get(f'{base_url}/rest/api/2/issue/KIZANO-1/transitions', json=TRANSITIONS)
        assert main(['transition', 'KIZANO-1', 'Done']) == 1
    captured: pytest.CaptureResult[str] = capsys.readouterr()
    assert captured.out == ''
    assert "can't move from In Progress to Done" in captured.err
    assert 'Agent Ready, Ready for Review' in captured.err
