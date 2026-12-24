import json
from pathlib import Path

import pytest
import responses
from responses import matchers

from kizano.tickets import JsonObject
from kizano.tickets.cli import main

ATTACHMENTS: list[JsonObject] = [
    {'id': '10', 'filename': 'run.log', 'created': '2026-12-01T09:00:00.000-0600'},
    {'id': '11', 'filename': 'run.log', 'created': '2026-12-02T09:00:00.000-0600'},
    {'id': '12', 'filename': '../escape.txt', 'created': '2026-12-02T09:30:00.000-0600'},
]


def mock_attachments(mock: responses.RequestsMock, base_url: str) -> None:
    mock.get(
        f'{base_url}/rest/api/2/issue/KIZANO-1',
        match=[matchers.query_param_matcher({'fields': 'attachment'})],
        json={'key': 'KIZANO-1', 'fields': {'attachment': ATTACHMENTS}},
    )


@pytest.mark.usefixtures('jira_config')
def test_attach_uploads_every_file(
    base_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    first: Path = tmp_path / 'a.log'
    second: Path = tmp_path / 'b.log'
    first.write_text('a')
    second.write_text('b')
    with responses.RequestsMock() as mock:
        url: str = f'{base_url}/rest/api/2/issue/KIZANO-1/attachments'
        mock.post(url, json=[{'id': 1, 'filename': 'a.log', 'size': 1}])
        mock.post(url, json=[{'id': 2, 'filename': 'b.log', 'size': 1}])
        assert main(['attach', 'KIZANO-1', str(first), str(second)]) == 0
    assert json.loads(capsys.readouterr().out)['attachments'] == [
        {'id': '1', 'filename': 'a.log', 'size': 1},
        {'id': '2', 'filename': 'b.log', 'size': 1},
    ]


@pytest.mark.usefixtures('jira_config')
def test_attach_checks_every_file_before_uploading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    present: Path = tmp_path / 'a.log'
    present.write_text('a')
    with responses.RequestsMock():
        assert main(['attach', 'KIZANO-1', str(present), str(tmp_path / 'missing.log')]) == 1
    assert 'not a file' in capsys.readouterr().err


@pytest.mark.usefixtures('jira_config')
def test_download_all_keeps_the_newest_per_name_inside_the_directory(
    base_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    out_dir: Path = tmp_path / 'out'
    with responses.RequestsMock() as mock:
        mock_attachments(mock, base_url)
        mock.get(f'{base_url}/rest/api/2/attachment/content/11', body=b'new')
        mock.get(f'{base_url}/rest/api/2/attachment/content/12', body=b'esc')
        assert main(['download', 'KIZANO-1', '-o', str(out_dir)]) == 0
    assert (out_dir / 'run.log').read_bytes() == b'new'
    assert (out_dir / 'escape.txt').read_bytes() == b'esc'
    assert not (tmp_path / 'escape.txt').exists()
    assert len(json.loads(capsys.readouterr().out)['files']) == 2


@pytest.mark.usefixtures('jira_config')
def test_download_by_name_to_a_file_path(
    base_url: str, tmp_path: Path,
) -> None:
    target: Path = tmp_path / 'latest.log'
    with responses.RequestsMock() as mock:
        mock_attachments(mock, base_url)
        mock.get(f'{base_url}/rest/api/2/attachment/content/11', body=b'new')
        assert main(['download', 'KIZANO-1', '--name', 'run.log', '-o', str(target)]) == 0
    assert target.read_bytes() == b'new'


@pytest.mark.usefixtures('jira_config')
def test_download_refuses_to_overwrite_without_force(
    base_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'run.log').write_bytes(b'old')
    with responses.RequestsMock() as mock:
        mock_attachments(mock, base_url)
        assert main(['download', 'KIZANO-1', '--name', 'run.log']) == 1
    assert 'refusing to overwrite' in capsys.readouterr().err
    assert (tmp_path / 'run.log').read_bytes() == b'old'
    with responses.RequestsMock() as mock:
        mock_attachments(mock, base_url)
        mock.get(f'{base_url}/rest/api/2/attachment/content/11', body=b'new')
        assert main(['download', 'KIZANO-1', '--name', 'run.log', '--force']) == 0
    assert (tmp_path / 'run.log').read_bytes() == b'new'


@pytest.mark.usefixtures('jira_config')
def test_download_unknown_name_lists_the_attachments(
    base_url: str, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock_attachments(mock, base_url)
        assert main(['download', 'KIZANO-1', '--name', 'nope.txt']) == 1
    assert "no attachment named 'nope.txt'; attachments: ../escape.txt, run.log" in \
        capsys.readouterr().err
