import io
import logging
import socket
from logging.handlers import SysLogHandler
from pathlib import Path

import pytest

import kizano


def test_logger_writes_every_level_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    # Syslog is off so the test doesn't depend on the host's syslog socket.
    log: logging.Logger = kizano.logger.getLogger('kizano.test', 'DEBUG', use_syslog=False)
    log.error('ERROR')
    log.warning('WARNING')
    log.info('INFO')
    log.debug('DEBUG')
    long_message: str = '__REALLY_LONG_MESSAGE__' * 2849
    log.info(long_message)
    err: str = capsys.readouterr().err
    for level in ('ERROR', 'WARNING', 'INFO', 'DEBUG'):
        assert f'{level}: {level}' in err
    assert long_message in err


def test_logger_uses_the_syslog_socket_only_if_there_is_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    path: Path = tmp_path / 'log'
    monkeypatch.setattr(kizano.logger, 'SYSLOG_SOCKETS', (str(path),))
    without: logging.Logger = kizano.logger.getLogger('kizano.test.nosocket', 'INFO')
    without.info('no socket')
    assert not any(isinstance(handler, SysLogHandler) for handler in without.handlers)
    assert 'no socket' in capsys.readouterr().err

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        server.listen()
        server.settimeout(5)
        kizano.logger.getLogger('kizano.test.socket', 'INFO').info('to syslog')
        assert b'to syslog' in server.accept()[0].recv(4096)
        off: logging.Logger = kizano.logger.getLogger('kizano.test.off', 'INFO', use_syslog=False)
        assert not any(isinstance(handler, SysLogHandler) for handler in off.handlers)


def test_log_command_keeps_stderr_when_there_is_no_syslog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(kizano.logger, 'SYSLOG_SOCKETS', (str(tmp_path / 'log'),))
    monkeypatch.setenv('NO_STDERR', '1')
    monkeypatch.setattr('sys.argv', ['log', 'kizano.test.command'])
    monkeypatch.setattr('sys.stdin', io.StringIO('a line\n'))
    kizano.logger.syslogger()
    assert 'a line' in capsys.readouterr().err
