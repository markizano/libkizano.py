
import copy
import os
import sys
import socket
import logging
from logging.handlers import SysLogHandler
from typing import Literal, NamedTuple, Optional, Union

# Where the local syslog daemon listens: Linux first, then macOS. On systemd hosts, /dev/log is a
# link to the journal's socket.
SYSLOG_SOCKETS: tuple[str, ...] = ('/dev/log', '/var/run/syslog')

LOCAL_HOSTS: frozenset[str] = frozenset({'', 'localhost', '127.0.0.1', '::1'})

SYSLOG_PROTOCOLS: dict[str, socket.SocketKind] = {
    'UDP': socket.SOCK_DGRAM,
    'TCP': socket.SOCK_STREAM,
}

# Handlers connect when a logger is created, usually at import, so an unreachable log host must not
# hold up the program for the minutes that the system's own timeout allows.
TCP_TIMEOUT_SECONDS: float = 5.0

class SyslogTarget(NamedTuple):
    '''Where to send syslog messages: a socket path, or a (host, port) pair.'''
    address: str | tuple[str, int]
    # None tries a datagram socket and then a stream socket. systemd and macOS listen on the first
    # kind, and syslog-ng can listen on the second.
    socktype: socket.SocketKind | None

def syslog_target() -> SyslogTarget | None:
    '''
    The log host that $LOG_HOST, $LOG_PORT (default 514) and $LOG_PROTO (UDP or TCP, default UDP)
    name. If $LOG_HOST is unset or is this machine, the local syslog socket, or None if there is
    none, such as in most containers.
    '''
    host: str = os.getenv('LOG_HOST', '').strip()
    if host.lower() in LOCAL_HOSTS:
        path: str | None = next((path for path in SYSLOG_SOCKETS if os.path.exists(path)), None)
        return SyslogTarget(path, None) if path else None
    port: str = os.getenv('LOG_PORT') or '514'
    if not port.isdecimal() or not 0 < int(port) < 65536:
        raise ValueError(f'LOG_PORT must be a number from 1 to 65535, not {port!r}')
    protocol: str = (os.getenv('LOG_PROTO') or 'UDP').upper()
    if protocol not in SYSLOG_PROTOCOLS:
        raise ValueError(f'LOG_PROTO must be UDP or TCP, not {protocol!r}')
    return SyslogTarget((host, int(port)), SYSLOG_PROTOCOLS[protocol])

# The most bytes that one syslog message can hold. macOS allows far fewer.
MAX_SYSLOG_BYTES: int = 2015 if sys.platform == 'darwin' else 65502

# Room for what SysLogHandler adds around the text: the priority, such as "<30>", and a NUL.
SYSLOG_FRAME_BYTES: int = 8

def split_utf8(text: str, size: int) -> list[str]:
    '''
    Split text into pieces of at most size bytes, without cutting a character in half.
    '''
    data: bytes = text.encode('utf-8', 'replace')
    pieces: list[str] = []
    start: int = 0
    while start < len(data):
        end: int = min(start + size, len(data))
        # A byte of the form 10xxxxxx continues a character, so back up to where that one starts.
        while end < len(data) and data[end] & 0xC0 == 0x80:
            end -= 1
        pieces.append(data[start:end].decode('utf-8'))
        start = end
    return pieces

class LocalSyslogHandler(SysLogHandler):
    def emit(self, record: logging.LogRecord) -> None:
        '''
        Break a message that is over the limit into several, because syslog rejects or cuts it
        otherwise. Each piece gets the usual prefix.
        '''
        limit: int = MAX_SYSLOG_BYTES - SYSLOG_FRAME_BYTES
        try:
            if len(self.format(record).encode('utf-8', 'replace')) <= limit:
                super().emit(record)
                return
            # format() above stored the traceback, if there is one, in exc_text.
            parts: list[str | None] = [record.getMessage(), record.exc_text, record.stack_info]
            text: str = '\n'.join(part for part in parts if part)
            # Other handlers get the same record after this one, so change only a copy.
            piece: logging.LogRecord = copy.copy(record)
            piece.args = piece.exc_info = piece.exc_text = piece.stack_info = None
            piece.msg = ''
            prefix: int = len(self.format(piece).encode('utf-8', 'replace'))
            for piece.msg in split_utf8(text, limit - prefix):
                super().emit(piece)
        except Exception:
            self.handleError(record)

class TcpSyslogHandler(LocalSyslogHandler):
    '''
    Syslog over TCP. SysLogHandler never reconnects a TCP socket, so after the log host restarts, a
    long-running program would lose every message.
    '''
    # Newlines separate messages in a TCP stream. rsyslog doesn't accept the default, a NUL.
    append_nul: bool = False

    def createSocket(self) -> None:
        self.unixsocket: bool = False
        self.socket = socket.create_connection(self.address, timeout=TCP_TIMEOUT_SECONDS)

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record) + '\n'

    def handleError(self, record: logging.LogRecord) -> None:
        # Without a socket, the next message opens a new one.
        if self.socket:
            self.socket.close()
            self.socket = None
        super().handleError(record)

def getLogger(name: str, log_level: Optional[Union[str, int]] = None, log_format: Literal['standard', 'json'] = 'standard', use_syslog: bool = True):
    '''
    Get a logger by the name provided. Set the log_level if you provide the second argument.
    If not, ask the environment for $LOG_LEVEL. If not, default to DEBUG.
    Also attaches a syslog handler that will handle large strings and stream the message
    to the syslog endpoint.
    @param log_level {enum:string} One of the logger levels.
    @param use_syslog {bool} Set to False to log only to stderr. When True, syslog_target() decides
      where the messages go. Syslog is skipped if it finds nowhere to send them.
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
    syslog_handler: LocalSyslogHandler | None = None
    syslog_error: OSError | None = None
    target: SyslogTarget | None = syslog_target() if use_syslog else None
    if target:
        handler_class: type[LocalSyslogHandler] = (
            TcpSyslogHandler if target.socktype == socket.SOCK_STREAM else LocalSyslogHandler
        )
        try:
            syslog_handler = handler_class(address=target.address, facility=SysLogHandler.LOG_DAEMON, socktype=target.socktype)
        except OSError as error:
            # Most programs create a logger at import. A log host that is down must not stop them.
            syslog_error = error
        else:
            syslog_handler.setLevel(log_level)
            syslog_handler.setFormatter(formatter)

    print_handler = logging.StreamHandler(sys.stderr)
    print_handler.setLevel(log_level)
    print_handler.setFormatter(formatter)

    logger = logging.getLogger(name)
    # Avoid duplicate log messages
    logger.propagate = False
    logger.setLevel(log_level)
    if syslog_handler:
        logger.addHandler(syslog_handler)
    logger.addHandler(print_handler)
    if syslog_error:
        logger.warning('Logging only to stderr, because the log host failed: %s', syslog_error)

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
    # Without syslog either, the messages go nowhere, and that is what the caller asked for.
    if 'NO_STDERR' in os.environ:
        for handler in list(log.handlers):
            if isinstance(handler, logging.StreamHandler):
                log.removeHandler(handler)
    for line in sys.stdin:
        log.info(line.strip())
