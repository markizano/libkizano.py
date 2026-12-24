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
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import kizano.logger
from kizano.tickets.admin import AdminClient, admin_token_from_config, avatar_mime_type
from kizano.tickets.client import (
    JiraClient,
    JiraConfigError,
    JiraHttpError,
    credentials_from_config,
)
from kizano.tickets.summary import get_ticket_summary
from kizano.tickets.types import JsonObject, TicketSummary
from kizano.tickets.wiki import markdown_to_wiki

WIKI_URL: str = 'https://github.com/markizano/libkizano.py/wiki/jira_tool'
EXIT_OK: int = 0
EXIT_FAILURE: int = 1
EXIT_USAGE: int = 2
# Validated before use because keys end up in URLs and JQL.
KEY_PATTERN: re.Pattern[str] = re.compile(r'^[A-Z][A-Z0-9_]*-[0-9]+$')
# Atlassian account IDs: a legacy hex ID, or a numeric prefix, a colon and a UUID. Validated
# because the ID goes into a URL path.
ACCOUNT_ID_PATTERN: re.Pattern[str] = re.compile(r'^[0-9A-Za-z]+(:[0-9A-Fa-f-]+)?$')

Handler = Callable[[JiraClient, argparse.Namespace], int]
AdminHandler = Callable[[AdminClient, argparse.Namespace], int]


class CommandError(Exception):
    '''A failure the command detected itself, such as an unavailable transition.'''


def issue_key(value: str) -> str:
    '''argparse type for an issue key such as KIZANO-123.'''
    key: str = value.strip().upper()
    if not KEY_PATTERN.match(key):
        raise argparse.ArgumentTypeError(f'not an issue key: {value!r}')
    return key


def account_id(value: str) -> str:
    '''argparse type for an Atlassian account ID such as 712020:<uuid>.'''
    account: str = value.strip()
    if not ACCOUNT_ID_PATTERN.match(account):
        raise argparse.ArgumentTypeError(f'not an account ID: {value!r}')
    return account


def cmd_get(client: JiraClient, args: argparse.Namespace) -> int:
    summary: TicketSummary = get_ticket_summary(client, args.key)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return EXIT_OK


def cmd_transition(client: JiraClient, args: argparse.Namespace) -> int:
    log: logging.Logger = logging.getLogger('kizano.tickets')
    issue: JsonObject = client.get_issue(args.key, ['status'])
    current: str = issue['fields']['status']['name']
    target: str = args.status.strip()
    # Retries of the same failure report call this again; landing on the status already held
    # counts as success so a retry doesn't fail the workflow step.
    if current.casefold() == target.casefold():
        log.warning('%s is already in %s; nothing to do', args.key, current)
        print(json.dumps({'key': args.key, 'from': current, 'to': current}))
        return EXIT_OK
    transitions: list[JsonObject] = client.get_transitions(args.key)
    # Match on the target status, not the transition name: transition names ("Agent Handoff")
    # change more often than the statuses they lead to.
    match: JsonObject | None = next(
        (item for item in transitions if item['to']['name'].casefold() == target.casefold()),
        None,
    )
    if match is None:
        available: list[str] = sorted({item['to']['name'] for item in transitions})
        raise CommandError(
            f'{args.key} can\'t move from {current} to {target}; '
            f'available statuses: {", ".join(available) or "N/A"}'
        )
    client.do_transition(args.key, str(match['id']))
    print(json.dumps({'key': args.key, 'from': current, 'to': match['to']['name']}))
    return EXIT_OK


def cmd_comment(client: JiraClient, args: argparse.Namespace) -> int:
    source: str = args.file
    markdown: str = sys.stdin.read() if source == '-' else Path(source).read_text(encoding='utf-8')
    if not markdown.strip():
        raise CommandError('the comment is empty')
    created: JsonObject = client.add_comment(args.key, markdown_to_wiki(markdown))
    print(json.dumps({'key': args.key, 'comment_id': str(created['id'])}))
    return EXIT_OK


def cmd_attach(client: JiraClient, args: argparse.Namespace) -> int:
    paths: list[Path] = [Path(name) for name in args.files]
    # Check every file first so a typo in the last one doesn't leave a partial upload.
    missing: list[str] = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise CommandError(f'not a file: {", ".join(missing)}')
    uploaded: list[JsonObject] = []
    for path in paths:
        for item in client.add_attachment(args.key, path):
            uploaded.append({
                'id': str(item['id']), 'filename': item['filename'], 'size': item.get('size', 0),
            })
    print(json.dumps({'key': args.key, 'attachments': uploaded}))
    return EXIT_OK


def _created(item: JsonObject) -> datetime:
    return datetime.strptime(item['created'], '%Y-%m-%dT%H:%M:%S.%f%z')


def _download_plan(
    attachments: list[JsonObject], name: str | None, output: str | None,
) -> list[tuple[JsonObject, Path]]:
    '''Pick the attachments to download and where each one goes.'''
    # Oldest first, so the newest attachment wins when two share a filename.
    ordered: list[JsonObject] = sorted(attachments, key=_created)
    newest: dict[str, JsonObject] = {item['filename']: item for item in ordered}
    if name is not None:
        if name not in newest:
            available: str = ', '.join(sorted(newest)) or 'N/A'
            raise CommandError(f'no attachment named {name!r}; attachments: {available}')
        target: Path = Path(output) if output else Path.cwd()
        destination: Path = target / Path(name).name if target.is_dir() else target
        return [(newest[name], destination)]
    directory: Path = Path(output) if output else Path.cwd()
    if directory.exists() and not directory.is_dir():
        raise CommandError(f'-o must be a directory when downloading every attachment: {output}')
    # Path(...).name drops any directory part, so a filename like "../x" can't escape directory.
    return [(item, directory / Path(item['filename']).name) for item in newest.values()]


def cmd_download(client: JiraClient, args: argparse.Namespace) -> int:
    issue: JsonObject = client.get_issue(args.key, ['attachment'])
    plan: list[tuple[JsonObject, Path]] = _download_plan(
        issue['fields'].get('attachment') or [], args.name, args.output,
    )
    # Refuse before writing anything, so a clash never leaves a partial download.
    clashes: list[str] = [str(path) for _, path in plan if path.exists()]
    if clashes and not args.force:
        raise CommandError(f'refusing to overwrite (use --force): {", ".join(clashes)}')
    written: list[str] = []
    for item, path in plan:
        path.parent.mkdir(parents=True, exist_ok=True)
        client.download_attachment(str(item['id']), path)
        written.append(str(path))
    print(json.dumps({'key': args.key, 'files': written}))
    return EXIT_OK


def cmd_set_avatar(admin: AdminClient, args: argparse.Namespace) -> int:
    image: Path = Path(args.image)
    if not image.is_file():
        raise CommandError(f'not a file: {image}')
    mime_type: str | None = avatar_mime_type(image)
    if mime_type is None:
        raise CommandError(f'not a PNG, JPEG or GIF image: {image}')
    admin.set_avatar(args.user_id, image, mime_type)
    print(json.dumps({'user_id': args.user_id, 'image': str(image)}))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    epilog: str = f'Docs: {WIKI_URL}'
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog='jira_tool',
        description='Read and update Jira issues through the REST API. Reads api_url, email and '
                    'api_key from the atlassian section of ~/.config/kizano/config.yml or '
                    '/etc/kizano/config.yml.',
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

    transition: argparse.ArgumentParser = commands.add_parser(
        'transition', help='move an issue to a status', epilog=epilog,
        description='Move an issue to the named status. Matching ignores case. Exits 0 when the '
                    'issue is already there, and 1 when no transition leads to that status.',
    )
    transition.add_argument('key', type=issue_key, help='issue key')
    transition.add_argument('status', help='target status name, for example "Ready for Review"')
    transition.set_defaults(handler=cmd_transition)

    comment: argparse.ArgumentParser = commands.add_parser(
        'comment', help='add a comment written in Markdown', epilog=epilog,
        description='Convert Markdown to Jira wiki markup and add it as a comment.',
    )
    comment.add_argument('key', type=issue_key, help='issue key')
    comment.add_argument(
        'file', nargs='?', default='-', help='Markdown file; omit or use - to read stdin',
    )
    comment.set_defaults(handler=cmd_comment)

    attach: argparse.ArgumentParser = commands.add_parser(
        'attach', help='upload files as attachments', epilog=epilog,
        description='Upload one or more files to an issue.',
    )
    attach.add_argument('key', type=issue_key, help='issue key')
    attach.add_argument('files', nargs='+', help='files to upload')
    attach.set_defaults(handler=cmd_attach)

    download: argparse.ArgumentParser = commands.add_parser(
        'download', help='save attachments locally', epilog=epilog,
        description='Save every attachment, or the newest one named --name. Without --name, '
                    '-o is a directory (created if missing). With --name, -o is a file path '
                    'unless it is an existing directory. Defaults to the current directory.',
    )
    download.add_argument('key', type=issue_key, help='issue key')
    download.add_argument('--name', help='download only the newest attachment with this filename')
    download.add_argument('-o', '--output', help='destination directory or file')
    download.add_argument('--force', action='store_true', help='overwrite existing files')
    download.set_defaults(handler=cmd_download)

    # Unsupported Atlassian endpoint: see the kizano.tickets.admin docstring and JRACLOUD-97763.
    set_avatar: argparse.ArgumentParser = commands.add_parser(
        'set-avatar', help="set an account's avatar (unsupported Atlassian endpoint)",
        epilog=epilog,
        description='Upload an avatar for a service or managed account through an internal '
                    'Atlassian Administration endpoint that Atlassian does not support; it may '
                    'stop working without notice (JRACLOUD-97763). Reads admin_token, an '
                    'organization admin API key, from the atlassian section of config.yml '
                    'instead of the Jira credentials.',
    )
    set_avatar.add_argument(
        '--user-id', required=True, type=account_id,
        help='account ID from Atlassian Administration, for example 712020:<uuid>',
    )
    set_avatar.add_argument('--image', required=True, help='PNG, JPEG or GIF file')
    set_avatar.set_defaults(admin_handler=cmd_set_avatar)

    return parser


def configure_logging() -> logging.Logger:
    '''Send the kizano.tickets loggers to stderr at $LOG_LEVEL (default WARNING).'''
    level: str = os.environ.get('LOG_LEVEL', 'WARNING').upper()
    # getConfig() logs through the kizano logger, which defaults to DEBUG. Without this, every
    # command prints which config files it loaded.
    logging.getLogger('kizano').setLevel(level)
    log: logging.Logger = logging.getLogger('kizano.tickets')
    # Replace the handlers on every call: when main() runs twice in one process (tests), this
    # logs each message once, to the current stderr instead of a stale one.
    for handler in list(log.handlers):
        log.removeHandler(handler)
    # Syslog is off: this is a CLI whose errors belong on the caller's stderr.
    return kizano.logger.getLogger('kizano.tickets', level, use_syslog=False)


def main(argv: list[str] | None = None, client: JiraClient | None = None) -> int:
    args: argparse.Namespace = build_parser().parse_args(argv)
    log: logging.Logger = configure_logging()
    # Admin commands authenticate with an admin API key and never need the Jira credentials.
    admin_handler: AdminHandler | None = getattr(args, 'admin_handler', None)
    try:
        if admin_handler is not None:
            return admin_handler(AdminClient(admin_token_from_config()), args)
        handler: Handler = args.handler
        active: JiraClient = client or JiraClient(credentials_from_config())
        return handler(active, args)
    except JiraConfigError as exc:
        log.exception('jira_tool %s: %s', args.command, exc)
        return EXIT_USAGE
    except (JiraHttpError, CommandError, OSError) as exc:
        log.exception('jira_tool %s: %s', args.command, exc)
        return EXIT_FAILURE
