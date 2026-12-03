import io
import json

import pytest

from kizano.tickets import TicketSummary, format_ticket
from kizano.tickets.cli import main as jira_tool
from kizano.tickets.formatter import main as jira_format

EXPECTED: str = '''KIZANO-1: Parent task
Status: In Progress | Type: Task | Parent: N/A | Sprint: 2026-DEC
Agent model: Sonnet | Agent effort: high
Assignee: Mark Harris | Reporter: Mark Harris
Labels: infrastructure

Links:
  blocks KIZANO-9: Runner image (To Do)

Subtasks:
  KIZANO-2 [Done] First (Haiku, N/A)
  KIZANO-3 [To Do] Second (N/A, low)

Attachments:
  run.log (9 bytes, id 10)

Description:
h2. Goal
Ship it.

Comments:
kizano-agent (2026-12-02T10:05:00.000-0600):
Run started.
'''


@pytest.mark.usefixtures('jira_site')
def test_get_piped_into_jira_format(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert jira_tool(['get', 'KIZANO-1']) == 0
    monkeypatch.setattr('sys.stdin', io.StringIO(capsys.readouterr().out))
    assert jira_format([]) == 0
    assert capsys.readouterr().out == EXPECTED


def test_empty_sections_read_n_a() -> None:
    ticket: TicketSummary = TicketSummary(
        key='KIZANO-5', summary='Bare', status='To Do', issue_type='Task', parent='N/A',
        sprint='N/A', agent_model='N/A', agent_effort='N/A', assignee='N/A', reporter='N/A',
        labels=[], description='N/A', links=[], comments=[], attachments=[], subtasks=[],
    )
    text: str = format_ticket(ticket)
    for line in ('Labels: N/A', 'Links: N/A', 'Subtasks: N/A', 'Attachments: N/A',
                 'Description: N/A', 'Comments: N/A'):
        assert line in text
    assert '\x1b[' not in text
    assert format_ticket(ticket, color=True).startswith('\x1b[1mKIZANO-5: Bare\x1b[0m')


def test_invalid_input_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'key': 'KIZANO-1'})))
    assert jira_format(['-']) == 1
    assert "can't render -: KeyError" in capsys.readouterr().err
