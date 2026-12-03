'''
Live flow against a real Jira site. It sits outside `testpaths`, so `uv run pytest` never collects
it; run it with `uv run pytest livetests`. It needs the credentials and JIRA_TOOL_TEST_KEY, which
names a scratch Task with at least one subtask. Each run adds a comment and an attachment to that
Task and moves it to In Progress and back.
'''
import json
import os
import uuid
from pathlib import Path

import pytest

from kizano.tickets import JsonObject, SubtaskSummary, TicketSummary
from kizano.tickets.cli import main

REQUIRED: tuple[str, ...] = (
    'ATLASSIAN_BASE_URL', 'ATLASSIAN_EMAIL', 'ATLASSIAN_API_KEY', 'JIRA_TOOL_TEST_KEY',
)


def require_env() -> str:
    '''The scratch ticket key. Fails loudly, instead of skipping, when the setup is missing.'''
    missing: list[str] = [name for name in REQUIRED if not os.environ.get(name)]
    assert not missing, f'live Jira test needs {", ".join(missing)}'
    return os.environ['JIRA_TOOL_TEST_KEY']


def run_stdout(capsys: pytest.CaptureFixture[str], argv: list[str]) -> str:
    '''Run jira_tool and return its stdout; a nonzero exit fails with its stderr.'''
    assert main(argv) == 0, capsys.readouterr().err
    return capsys.readouterr().out


def run_json(capsys: pytest.CaptureFixture[str], argv: list[str]) -> JsonObject:
    result: JsonObject = json.loads(run_stdout(capsys, argv))
    return result


def get_ticket(capsys: pytest.CaptureFixture[str], key: str) -> TicketSummary:
    ticket: TicketSummary = json.loads(run_stdout(capsys, ['get', key]))
    return ticket


def test_live_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    key: str = require_env()
    # The comment check looks for token alone: it's plain hex, so the Markdown to wiki markup
    # conversion leaves it unchanged, while "jira_tool" around it comes back as "jira\_tool".
    token: str = uuid.uuid4().hex[:8]
    marker: str = f'jira_tool live test {token}'

    before: TicketSummary = get_ticket(capsys, key)
    assert before['key'] == key
    subtasks: list[SubtaskSummary] = before['subtasks']
    assert subtasks, f'{key} needs at least one subtask'
    assert [task['key'] for task in subtasks] == sorted(
        (task['key'] for task in subtasks), key=lambda k: int(k.split('-')[1]),
    )
    assert any(task['agent_model'] != 'N/A' for task in subtasks)

    report: Path = tmp_path / 'report.md'
    report.write_text(f'## {marker}\n\n- uses `jira_tool` with --force\n', encoding='utf-8')
    run_json(capsys, ['comment', key, str(report)])

    log_file: Path = tmp_path / 'live.log'
    log_file.write_text(marker, encoding='utf-8')
    run_json(capsys, ['attach', key, str(log_file)])

    after: TicketSummary = get_ticket(capsys, key)
    bodies: list[str] = [comment['body'] for comment in after['comments']]
    assert any(token in body for body in bodies), f'no comment holds {token}: {bodies[-3:]}'
    assert any(item['filename'] == 'live.log' for item in after['attachments'])

    copy: Path = tmp_path / 'copy.log'
    run_json(capsys, ['download', key, '--name', 'live.log', '-o', str(copy)])
    assert copy.read_text(encoding='utf-8') == marker

    original: str = before['status']
    target: str = 'In Progress' if original != 'In Progress' else 'To Do'
    try:
        moved: JsonObject = run_json(capsys, ['transition', key, target])
        assert moved['to'] == target
    finally:
        run_json(capsys, ['transition', key, original])
