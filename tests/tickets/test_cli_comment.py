import io
import json
from pathlib import Path

import pytest
import responses
from responses import matchers

from kizano.tickets.cli import main


@pytest.mark.usefixtures('jira_config')
def test_comment_from_stdin_posts_wiki_markup(
    base_url: str, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('sys.stdin', io.StringIO('## Run failed\n\nSee **the log**.\n'))
    with responses.RequestsMock() as mock:
        mock.post(
            f'{base_url}/rest/api/2/issue/KIZANO-1/comment',
            match=[matchers.json_params_matcher({'body': 'h2. Run failed\n\nSee *the log*.'})],
            status=201,
            json={'id': 10001},
        )
        assert main(['comment', 'KIZANO-1']) == 0
    assert json.loads(capsys.readouterr().out) == {'key': 'KIZANO-1', 'comment_id': '10001'}


@pytest.mark.usefixtures('jira_config')
def test_comment_from_file(base_url: str, tmp_path: Path) -> None:
    report: Path = tmp_path / 'report.md'
    report.write_text('Run failed: `exit 1`\n', encoding='utf-8')
    with responses.RequestsMock() as mock:
        mock.post(
            f'{base_url}/rest/api/2/issue/KIZANO-1/comment',
            match=[matchers.json_params_matcher({'body': 'Run failed: {{exit 1}}'})],
            status=201,
            json={'id': '10002'},
        )
        assert main(['comment', 'KIZANO-1', str(report)]) == 0


@pytest.mark.usefixtures('jira_config')
def test_empty_comment_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('sys.stdin', io.StringIO('  \n'))
    assert main(['comment', 'KIZANO-1', '-']) == 1
    assert 'the comment is empty' in capsys.readouterr().err
