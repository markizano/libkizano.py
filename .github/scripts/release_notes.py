#!/usr/bin/env python3
'''
Print the part of CHANGELOG.md that belongs to a release, ready for a GitHub release.

It's the section whose heading is the version. If there is none, it's the Unreleased section, so a
tag still gets its notes when nobody titled the section first.

Usage: release_notes.py TAG [CHANGELOG]
'''
import re
import sys
from pathlib import Path

UNRELEASED: str = 'unreleased'

# "## 1.3.0", and also "## [1.3.0]" and "## v1.3.0 - 2026-12-24".
HEADING: re.Pattern[str] = re.compile(r'^## +\[?v?(?P<name>[^\]\s]+)')
FENCE: re.Pattern[str] = re.compile(r'^\s*(```|~~~)')
# A line that starts a block of its own: a heading, list item, table row, or quote.
BLOCK_START: re.Pattern[str] = re.compile(r'^\s*(#{1,6} |[-*+] |\d+[.)] |\||>)')
# A line that can't continue on the next one: a heading, a table row, or a deliberate line break.
BLOCK_END: re.Pattern[str] = re.compile(r'^\s*(#{1,6} |\|)|(  |\\)$')


def parse_sections(changelog: str) -> dict[str, str]:
    '''Map each version, or "unreleased", to the text under its heading.'''
    sections: dict[str, list[str]] = {}
    current: list[str] = []
    in_code: bool = False
    for line in changelog.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        heading: re.Match[str] | None = None if in_code else HEADING.match(line)
        if heading:
            current = sections.setdefault(heading['name'].lower(), [])
        else:
            current.append(line)
    return {name: '\n'.join(lines).strip() for name, lines in sections.items()}


def unwrap(text: str) -> str:
    '''
    Join the lines of each paragraph and list item. GitHub shows a line break in release notes for
    every newline, unlike in a Markdown file, and the changelog wraps at 100 columns.
    '''
    lines: list[str] = []
    in_code: bool = False
    # Whether the previous line is text that the next line can continue.
    open_text: bool = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_code = not in_code
            open_text = False
            lines.append(line)
        elif in_code:
            lines.append(line)
        elif open_text and line.strip() and not BLOCK_START.match(line):
            lines[-1] += f' {line.strip()}' if not line.endswith('  ') else f' {line.lstrip()}'
            open_text = not BLOCK_END.search(line)
        else:
            lines.append(line)
            open_text = bool(line.strip()) and not BLOCK_END.search(line)
    return '\n'.join(lines)


def main(arguments: list[str]) -> int:
    if len(arguments) not in (1, 2):
        print('Usage: release_notes.py TAG [CHANGELOG]', file=sys.stderr)
        return 2
    version: str = arguments[0].removeprefix('v')
    path: Path = Path(arguments[1] if len(arguments) == 2 else 'CHANGELOG.md')
    sections: dict[str, str] = parse_sections(path.read_text(encoding='utf-8'))
    notes: str = sections.get(version.lower(), '')
    if not notes:
        notes = sections.get(UNRELEASED, '')
        if notes:
            # GitHub Actions shows a line in this format as a warning on the run.
            print(
                f'::warning file={path}::No section for {version}, so the release uses Unreleased. '
                f'Title it "## {version}", or the next release repeats these notes.',
                file=sys.stderr,
            )
    if not notes:
        print(
            f'::error file={path}::Nothing to release: {path} has no text under "## {version}" or '
            '"## Unreleased".', file=sys.stderr,
        )
        return 1
    print(unwrap(notes))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
