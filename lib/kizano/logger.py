
import os
import sys
import socket
import logging
from logging.handlers import SysLogHandler
from typing import Literal, Optional, Union

# Where the local syslog daemon listens: Linux first, then macOS.
SYSLOG_SOCKETS: tuple[str, ...] = ('/dev/log', '/var/run/syslog')

def syslog_socket() -> str | None:
    '''
    The local syslog socket, or None if this machine has none, such as in most containers.
    '''
    return next((path for path in SYSLOG_SOCKETS if os.path.exists(path)), None)

class LocalSyslogHandler(SysLogHandler):
    def emit(self, record):
        '''
        Takes a log message and breaks it out into multiple messages if it exceeds 64k for syslogger.
        Overload function since the original will throw an error if message is over the limit.
        '''
        maxlen = 2015 if sys.platform == 'darwin' else 65502
        mesg = record.getMessage()
        if len(mesg) > maxlen:
            while len(mesg) > maxlen:
                record.msg = mesg[0:maxlen]
                super().emit(record)
                mesg = mesg[maxlen:]
        else:
            super().emit(record)

def getLogger(name: str, log_level: Optional[Union[str, int]] = None, log_format: Literal['standard', 'json'] = 'standard', use_syslog: bool = True):
    '''
    Get a logger by the name provided. Set the log_level if you provide the second argument.
    If not, ask the environment for $LOG_LEVEL. If not, default to DEBUG.
    Also attaches a syslog handler that will handle large strings and stream the message
    to the syslog endpoint.
    @param log_level {enum:string} One of the logger levels.
    @param use_syslog {bool} Set to False to log only to stderr. When True, syslog is still skipped
      if the machine has no local syslog socket.
    @return {@logging.getLogger()}
    '''
    log_levels = ['DEBUG', 'INFO', 'WARN', 'WARNING', 'ERROR', 'FATAL', 'CRITICAL']
    log_level_map = dict([ (_ll, getattr(logging, _ll)) for _ll in log_levels ])
    if not log_level:
        #@throws KeyError if $LOG_LEVEL is set to invalid log level as described
        # by above array $log_level_map
        log_level = log_level_map[ os.getenv('LOG_LEVEL', 'DEBUG').upper() ]
    logFormats = {
        'standard': '%(asctime)s N=%(name)s F=%(funcName)s PID=%(process)d %(levelname)s: %(message)s',
        'json': '{ "time": "%(asctime)s", "function": "%(name)s.%(funcName)s", "pid": "%(process)d", "level": "%(levelname)s", "message", "%(message)s" }',
        'csv': '%(asctime)s,%(name)s.%(funcName)s,%(levelname)s,%(message)s',
    }
    format_str = logFormats.get(log_format, 'standard')
    logging.basicConfig(format=format_str, datefmt='%F %T')

    formatter = logging.Formatter(format_str)
    # Without a local socket there is no syslog. Sending to UDP on localhost instead would discard
    # every message without an error when nothing listens there.
    syslog_address: str | None = syslog_socket() if use_syslog else None
    if syslog_address:
        syslog_handler = LocalSyslogHandler(address=syslog_address, facility=SysLogHandler.LOG_DAEMON, socktype=socket.SOCK_STREAM)
        syslog_handler.setLevel(log_level)
        syslog_handler.setFormatter(formatter)

    print_handler = logging.StreamHandler(sys.stderr)
    print_handler.setLevel(log_level)
    print_handler.setFormatter(formatter)

    logger = logging.getLogger(name)
    # Avoid duplicate log messages
    logger.propagate = False
    logger.setLevel(log_level)
    if syslog_address:
        logger.addHandler(syslog_handler)
    logger.addHandler(print_handler)

    return logger

def syslogger():
    '''
    Command line entry point that allows me to accept stdin as a lot of log messages
    and then send them to the syslog endpoint.
    My challenge with /usr/bin/logger is the time format is not iso8601 and I can't
    control the format of the message.
    '''
    prog = sys.argv[1] or 'log'
    log = getLogger(prog, log_format=os.environ.get('LOG_FORMAT', 'standard'))
    # Without syslog, stderr is the only output left, so keep it instead of losing the messages.
    if 'NO_STDERR' in os.environ and syslog_socket():
        for handler in list(log.handlers):
            if isinstance(handler, logging.StreamHandler):
                log.removeHandler(handler)
    for line in sys.stdin:
        log.info(line.strip())
