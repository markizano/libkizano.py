'''
jira_format: renders the JSON from `jira_tool get` as text for a person to read.

Usage: `jira_tool get KIZANO-123 | jira_format`, or `jira_format ticket.json`.
'''
import argparse
import json
import logging
import os
import sys
from pathlib import Path

from kizano.tickets.cli import configure_logging
from kizano.tickets.types import NA, TicketSummary

WIKI_URL: str = 'https://github.com/markizano/libkizano.py/wiki/jira_format'
BOLD: str = '\x1b[1m'
RESET: str = '\x1b[0m'
INDENT: str = '  '


def _heading(text: str, color: bool) -> str:
    return f'{BOLD}{text}{RESET}' if color else text


def _section(title: str, lines: list[str], color: bool) -> str:
    '''A titled block. An empty block reads "Title: N/A" so every section always shows.'''
    if not lines:
        return f'{_heading(title, color)}: {NA}'
    return f'{_heading(title, color)}:\n' + '\n'.join(lines)


def format_ticket(ticket: TicketSummary, color: bool = False) -> str:
    '''Render a TicketSummary as plain text, with bold headings when color is True.'''
    header: list[str] = [
        _heading(f'{ticket["key"]}: {ticket["summary"]}', color),
        f'Status: {ticket["status"]} | Type: {ticket["issue_type"]} | '
        f'Parent: {ticket["parent"]} | Sprint: {ticket["sprint"]}',
        f'Agent model: {ticket["agent_model"]} | Agent effort: {ticket["agent_effort"]}',
        f'Assignee: {ticket["assignee"]} | Reporter: {ticket["reporter"]}',
        f'Labels: {", ".join(ticket["labels"]) or NA}',
    ]
    links: list[str] = [
        f'{INDENT}{link["relation"]} {link["key"]}: {link["summary"]} ({link["status"]})'
        for link in ticket['links']
    ]
    subtasks: list[str] = [
        f'{INDENT}{task["key"]} [{task["status"]}] {task["summary"]} '
        f'({task["agent_model"]}, {task["agent_effort"]})'
        for task in ticket['subtasks']
    ]
    attachments: list[str] = [
        f'{INDENT}{item["filename"]} ({item["size"]} bytes, id {item["id"]})'
        for item in ticket['attachments']
    ]
    comments: list[str] = [
        f'{comment["author"]} ({comment["created"]}):\n{comment["body"]}'
        for comment in ticket['comments']
    ]
    description: list[str] = [] if ticket['description'] == NA else [ticket['description']]
    blocks: list[str] = [
        '\n'.join(header),
        _section('Links', links, color),
        _section('Subtasks', subtasks, color),
        _section('Attachments', attachments, color),
        _section('Description', description, color),
        _section('Comments', ['\n\n'.join(comments)] if comments else [], color),
    ]
    return '\n\n'.join(blocks)


def main(argv: list[str] | None = None) -> int:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog='jira_format',
        description='Render the JSON from `jira_tool get` as readable text.',
        epilog=f'Docs: {WIKI_URL}',
    )
    parser.add_argument(
        'file', nargs='?', default='-', help='JSON file; omit or use - to read stdin',
    )
    args: argparse.Namespace = parser.parse_args(argv)
    log: logging.Logger = configure_logging()
    try:
        raw: str = sys.stdin.read() if args.file == '-' else Path(args.file).read_text('utf-8')
        ticket: TicketSummary = json.loads(raw)
        # Honors the NO_COLOR convention (no-color.org) and skips color when piped.
        color: bool = sys.stdout.isatty() and 'NO_COLOR' not in os.environ
        print(format_ticket(ticket, color))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.exception("jira_format: can't render %s: %s: %s", args.file, type(exc).__name__, exc)
        return 1
    return 0
