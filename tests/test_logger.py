import logging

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
