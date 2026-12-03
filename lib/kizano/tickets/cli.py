'''
jira_tool: a direct Jira REST fallback for agent workflows when Atlassian MCP isn't available.

Each subcommand prints its result to stdout. Errors go to stderr with the HTTP status and Jira's
error messages. Exit codes: 0 success, 1 a Jira or command failure, 2 bad usage or missing
credentials.
'''
import argparse
import json
import logging
import os
import re
from collections.abc import Callable

import kizano.logger
from kizano.tickets.client import JiraClient, JiraConfigError, JiraHttpError, credentials_from_env
from kizano.tickets.summary import get_ticket_summary
from kizano.tickets.types import TicketSummary

WIKI_URL: str = 'https://github.com/markizano/libkizano.py/wiki/jira_tool'
EXIT_OK: int = 0
EXIT_FAILURE: int = 1
EXIT_USAGE: int = 2
# Validated before use because keys end up in URLs and JQL.
KEY_PATTERN: re.Pattern[str] = re.compile(r'^[A-Z][A-Z0-9_]*-[0-9]+$')

Handler = Callable[[JiraClient, argparse.Namespace], int]


class CommandError(Exception):
    '''A failure the command detected itself, such as an unavailable transition.'''


def issue_key(value: str) -> str:
    '''argparse type for an issue key such as KIZANO-123.'''
    key: str = value.strip().upper()
    if not KEY_PATTERN.match(key):
        raise argparse.ArgumentTypeError(f'not an issue key: {value!r}')
    return key


def cmd_get(client: JiraClient, args: argparse.Namespace) -> int:
    summary: TicketSummary = get_ticket_summary(client, args.key)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    epilog: str = f'Docs: {WIKI_URL}'
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog='jira_tool',
        description='Read and update Jira issues through the REST API. Reads '
                    'ATLASSIAN_BASE_URL, ATLASSIAN_EMAIL and ATLASSIAN_API_KEY.',
        epilog=epilog,
    )
    commands: argparse._SubParsersAction = parser.add_subparsers(
        dest='command', required=True, metavar='command',
    )

    get: argparse.ArgumentParser = commands.add_parser(
        'get', help='print an issue as JSON', epilog=epilog,
        description='Print an issue, its comments and its subtasks as JSON.',
    )
    get.add_argument('key', type=issue_key, help='issue key, for example KIZANO-123')
    get.set_defaults(handler=cmd_get)

    return parser


def configure_logging() -> logging.Logger:
    '''Send the kizano.tickets loggers to stderr at $LOG_LEVEL (default WARNING).'''
    log: logging.Logger = logging.getLogger('kizano.tickets')
    # Replace the handlers on every call: when main() runs twice in one process (tests), this
    # logs each message once, to the current stderr instead of a stale one.
    for handler in list(log.handlers):
        log.removeHandler(handler)
    # Syslog is off: this is a CLI whose errors belong on the caller's stderr.
    return kizano.logger.getLogger(
        'kizano.tickets', os.environ.get('LOG_LEVEL', 'WARNING').upper(), use_syslog=False,
    )


def main(argv: list[str] | None = None, client: JiraClient | None = None) -> int:
    args: argparse.Namespace = build_parser().parse_args(argv)
    log: logging.Logger = configure_logging()
    handler: Handler = args.handler
    try:
        active: JiraClient = client or JiraClient(credentials_from_env())
        return handler(active, args)
    except JiraConfigError as exc:
        log.exception('jira_tool %s: %s', args.command, exc)
        return EXIT_USAGE
    except (JiraHttpError, CommandError, OSError) as exc:
        log.exception('jira_tool %s: %s', args.command, exc)
        return EXIT_FAILURE
