import io
import logging
import socket
import threading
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


@pytest.fixture(autouse=True)
def syslog_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    '''A syslog socket path that nothing listens on yet, whatever this machine has.'''
    path: Path = tmp_path / 'log'
    monkeypatch.setattr(kizano.logger, 'SYSLOG_SOCKETS', (str(path),))
    for name in ('LOG_HOST', 'LOG_PORT', 'LOG_PROTO', 'NO_STDERR'):
        monkeypatch.delenv(name, raising=False)
    return path


def has_syslog(log: logging.Logger) -> bool:
    return any(isinstance(handler, SysLogHandler) for handler in log.handlers)


def test_without_a_socket_only_stderr_is_used(capsys: pytest.CaptureFixture[str]) -> None:
    log: logging.Logger = kizano.logger.getLogger('kizano.test.nosocket', 'INFO')
    log.info('no socket')
    assert not has_syslog(log)
    assert 'no socket' in capsys.readouterr().err


# systemd and macOS listen on a datagram socket. syslog-ng can listen on a stream socket.
@pytest.mark.parametrize('kind', [socket.SOCK_DGRAM, socket.SOCK_STREAM])
@pytest.mark.parametrize('host', [None, 'localhost'])
def test_the_local_socket_works_whatever_its_type(
    kind: socket.SocketKind, host: str | None, syslog_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if host:
        monkeypatch.setenv('LOG_HOST', host)
    with socket.socket(socket.AF_UNIX, kind) as server:
        server.bind(str(syslog_path))
        if kind is socket.SOCK_STREAM:
            server.listen()
        server.settimeout(5)
        kizano.logger.getLogger(f'kizano.test.{kind.name}.{host}', 'INFO').info('to syslog')
        receiver: socket.socket = server.accept()[0] if kind is socket.SOCK_STREAM else server
        assert b'to syslog' in receiver.recv(4096)
        assert 'Logging error' not in capsys.readouterr().err
        off: logging.Logger = kizano.logger.getLogger('kizano.test.off', 'INFO', use_syslog=False)
        assert not has_syslog(off)


# "é" and the emoji are 2 and 4 bytes long, so an odd limit falls inside a character.
@pytest.mark.parametrize('limit', [2015, 65502])
def test_a_long_message_arrives_whole_and_leaves_stderr_alone(
    limit: int, syslog_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(kizano.logger, 'MAX_SYSLOG_BYTES', limit)
    message: str = '100% START ' + 'aé😀' * 12000 + ' END'
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server:
        server.bind(str(syslog_path))
        server.settimeout(5)
        received: list[bytes] = []

        def receive() -> None:
            while not received or b'ValueError: boom' not in received[-1]:
                received.append(server.recv(1 << 17))
        # The socket holds only a few messages, so read while the logger writes.
        reader: threading.Thread = threading.Thread(target=receive)
        reader.start()
        log: logging.Logger = kizano.logger.getLogger(f'kizano.test.long.{limit}', 'INFO')
        try:
            raise ValueError('boom')
        except ValueError:
            log.exception('%s', message)
        reader.join(10)
    assert len(received) > 1
    assert max(map(len, received)) <= limit
    pieces: list[str] = [part.decode().rstrip('\0').split('ERROR: ', 1)[1] for part in received]
    assert ''.join(pieces).startswith(message + '\nTraceback')
    err: str = capsys.readouterr().err
    assert message in err and 'ValueError: boom' in err


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> str:
    '''127.0.0.2 stands in for another machine: it's reachable, but isn't a name for this one.'''
    monkeypatch.setenv('LOG_HOST', '127.0.0.2')
    return '127.0.0.2'


def test_log_host_gets_messages_over_udp(remote: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
        server.bind((remote, 0))
        server.settimeout(5)
        monkeypatch.setenv('LOG_PORT', str(server.getsockname()[1]))
        kizano.logger.getLogger('kizano.test.udp', 'INFO').info('over udp')
        assert b'over udp' in server.recv(4096)


def test_log_host_gets_messages_over_tcp_and_after_a_restart(
    remote: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('LOG_PROTO', 'tcp')
    with socket.create_server((remote, 0)) as server:
        server.settimeout(5)
        monkeypatch.setenv('LOG_PORT', str(server.getsockname()[1]))
        log: logging.Logger = kizano.logger.getLogger('kizano.test.tcp', 'INFO')
        first: socket.socket = server.accept()[0]
        log.info('one')
        log.info('two')
        received: bytes = b''
        while received.count(b'\n') < 2:
            received += first.recv(4096)
        assert [line[-3:] for line in received.splitlines()] == [b'one', b'two']

        # The first writes after a restart can be lost, because TCP reports the failure late.
        first.close()
        server.settimeout(0.2)
        for _ in range(20):
            log.info('again')
            try:
                second: socket.socket = server.accept()[0]
                break
            except TimeoutError:
                continue
        else:
            pytest.fail('the logger never reconnected')
        log.info('back')
        second.settimeout(5)
        assert b'again' in second.recv(4096)
        second.close()


def test_a_log_host_that_is_down_does_not_stop_the_program(
    remote: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as unused:
        unused.bind((remote, 0))
        monkeypatch.setenv('LOG_PORT', str(unused.getsockname()[1]))
        monkeypatch.setenv('LOG_PROTO', 'TCP')
        kizano.logger.getLogger('kizano.test.down', 'INFO').info('still here')
    err: str = capsys.readouterr().err
    assert 'Logging only to stderr' in err
    assert 'still here' in err


@pytest.mark.parametrize(('name', 'value'), [
    ('LOG_PORT', 'syslog'), ('LOG_PORT', '70000'), ('LOG_PROTO', 'SCTP'),
])
def test_a_bad_log_host_setting_is_named(
    name: str, value: str, remote: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        kizano.logger.getLogger('kizano.test.bad', 'INFO')


def test_log_command_honours_no_stderr_even_without_syslog(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('sys.argv', ['log', 'kizano.test.command'])
    monkeypatch.setattr('sys.stdin', io.StringIO('first\n'))
    kizano.logger.syslogger()
    assert 'first' in capsys.readouterr().err
    monkeypatch.setenv('NO_STDERR', '1')
    monkeypatch.setattr('sys.argv', ['log', 'kizano.test.quiet'])
    monkeypatch.setattr('sys.stdin', io.StringIO('second\n'))
    kizano.logger.syslogger()
    assert capsys.readouterr() == ('', '')
