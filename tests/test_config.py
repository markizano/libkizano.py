import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

import kizano
from kizano import Config
from kizano.tickets import AtlassianConfig


@pytest.fixture
def config_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Path]]:
    '''A system and a user config path in a temporary directory, in the order they're read.'''
    files: list[Path] = [tmp_path / 'etc.yml', tmp_path / 'home.yml']
    monkeypatch.setattr(
        Config, 'getConfigFiles', staticmethod(lambda: [str(path) for path in files]),
    )
    Config.clearCache()
    yield files
    Config.clearCache()


def test_default_paths_follow_home_and_app_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HOME', '/home/somebody')
    monkeypatch.setattr(Config, 'APP_NAME', 'myapp')
    assert Config.getConfigFiles() == [
        '/etc/myapp/config.yml', '/home/somebody/.config/myapp/config.yml',
    ]


def test_user_config_overlays_system_config(config_files: list[Path]) -> None:
    config_files[0].write_text('atlassian:\n  email: system@example.com\n  api_key: abc\n')
    config_files[1].write_text('atlassian:\n  email: user@example.com\n')
    section: AtlassianConfig = kizano.getConfig()['atlassian']
    assert section == {'email': 'user@example.com', 'api_key': 'abc'}


@pytest.mark.parametrize('content', [
    # Invalid YAML: the parser's message quotes the line that failed.
    'atlassian:\n  api_key: "secret-token\n',
    'atlassian:\n  api_key: secret-token: oops\n',
    # Valid YAML that isn't a mapping: the merge error quotes the whole document.
    '- secret-token\n',
])
def test_a_broken_config_is_reported_without_its_content(
    content: str, config_files: list[Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_files[1].write_text(content)
    messages: list[str] = []
    monkeypatch.setattr(logging.getLogger('kizano'), 'warning', messages.append)
    assert kizano.getConfig() == {}
    assert len(messages) == 1
    assert str(config_files[1]) in messages[0]
    assert 'secret-token' not in messages[0]
