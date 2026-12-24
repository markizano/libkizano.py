import json
from collections.abc import Callable
from pathlib import Path

import pytest
import responses
from responses import matchers

from kizano.tickets import AtlassianConfig
from kizano.tickets.admin import ADMIN_GATEWAY_URL
from kizano.tickets.cli import main

ACCOUNT_ID: str = '712020:3f1c9d1e-6a2b-4f0e-9c7d-1b2a3c4d5e6f'
AVATAR_URL: str = f'{ADMIN_GATEWAY_URL}/users/{ACCOUNT_ID}/manage/avatar'
ADMIN_TOKEN: str = 'admin-secret'


@pytest.fixture
def admin_config(write_config: Callable[[AtlassianConfig], None]) -> None:
    '''Only the admin key: set-avatar must work without any Jira credentials.'''
    write_config({'admin_token': ADMIN_TOKEN})


@pytest.fixture
def avatar(tmp_path: Path) -> Path:
    image: Path = tmp_path / 'kizano-agent.png'
    image.write_bytes(b'\x89PNG\r\n\x1a\n')
    return image


@pytest.mark.usefixtures('admin_config')
def test_set_avatar_puts_the_image_with_the_admin_key(
    avatar: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock.put(
            AVATAR_URL,
            match=[matchers.header_matcher({'Authorization': f'Bearer {ADMIN_TOKEN}'})],
            status=204,
        )
        assert main(['set-avatar', '--user-id', ACCOUNT_ID, '--image', str(avatar)]) == 0
        body: bytes = mock.calls[0].request.body
    assert b'name="file"; filename="kizano-agent.png"' in body
    assert b'Content-Type: image/png' in body
    assert json.loads(capsys.readouterr().out) == {'user_id': ACCOUNT_ID, 'image': str(avatar)}


@pytest.mark.usefixtures('admin_config')
def test_set_avatar_errors_never_show_the_admin_key(
    avatar: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    with responses.RequestsMock() as mock:
        mock.put(AVATAR_URL, status=401, json={'errorMessages': ['Unauthorized']})
        assert main(['set-avatar', '--user-id', ACCOUNT_ID, '--image', str(avatar)]) == 1
    err: str = capsys.readouterr().err
    assert 'HTTP 401' in err
    assert ADMIN_TOKEN not in err


@pytest.mark.usefixtures('jira_config')
def test_set_avatar_needs_the_admin_key(
    avatar: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(['set-avatar', '--user-id', ACCOUNT_ID, '--image', str(avatar)]) == 2
    assert 'atlassian.admin_token' in capsys.readouterr().err


@pytest.mark.usefixtures('admin_config')
def test_set_avatar_rejects_files_atlassian_cannot_use(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    text_file: Path = tmp_path / 'avatar.txt'
    text_file.write_text('not an image')
    with responses.RequestsMock():
        assert main(['set-avatar', '--user-id', ACCOUNT_ID, '--image', str(text_file)]) == 1
        assert main(
            ['set-avatar', '--user-id', ACCOUNT_ID, '--image', str(tmp_path / 'missing.png')],
        ) == 1
    err: str = capsys.readouterr().err
    assert 'not a PNG, JPEG or GIF image' in err
    assert 'not a file' in err


def test_set_avatar_rejects_an_account_id_that_could_change_the_url(avatar: Path) -> None:
    with pytest.raises(SystemExit) as caught:
        main(['set-avatar', '--user-id', '../users/other', '--image', str(avatar)])
    assert caught.value.code == 2
