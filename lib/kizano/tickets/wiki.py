'''
Converts Markdown to Jira wiki markup, the format the REST v2 comment API renders.

mistune parses the Markdown into an AST; this module walks the AST. Walking the AST, instead of
using mistune's renderer callbacks, keeps the list depth needed for wiki list prefixes
("*", "**", "#*").
'''
import re
from typing import Any

import mistune

Token = dict[str, Any]

# Languages Jira's {code} macro highlights. Any other language falls back to {noformat}, because
# Jira shows an error panel for a language it doesn't know.
CODE_LANGUAGES: frozenset[str] = frozenset({
    'bash', 'c', 'cpp', 'css', 'go', 'groovy', 'html', 'java', 'javascript', 'js', 'json',
    'perl', 'php', 'python', 'ruby', 'scala', 'sh', 'sql', 'swift', 'xml', 'yaml',
})

# Characters that start wiki formatting anywhere in a line.
_ESCAPE_ANYWHERE: re.Pattern[str] = re.compile(r'([*_{}\[\]|!^~+])')
# A hyphen that doesn't follow a word character can start strikethrough, and "--" or "---"
# render as dashes. Hyphens inside words, as in issue keys like KIZANO-225, stay as they are so
# Jira still links them.
_ESCAPE_HYPHEN: re.Pattern[str] = re.compile(r'(?<!\w)-')
# "#" at the start of a line starts a numbered list.
_ESCAPE_LINE_HASH: re.Pattern[str] = re.compile(r'(?m)^#')

_parse: mistune.Markdown = mistune.create_markdown(
    renderer=None, plugins=['strikethrough', 'table'],
)


def _escape(text: str) -> str:
    text = _ESCAPE_ANYWHERE.sub(r'\\\1', text)
    text = _ESCAPE_HYPHEN.sub(r'\\-', text)
    return _ESCAPE_LINE_HASH.sub(r'\\#', text)


def _inline(tokens: list[Token]) -> str:
    parts: list[str] = []
    for token in tokens:
        kind: str = token['type']
        children: list[Token] = token.get('children', [])
        if kind == 'text':
            parts.append(_escape(token['raw']))
        elif kind == 'strong':
            parts.append(f'*{_inline(children)}*')
        elif kind == 'emphasis':
            parts.append(f'_{_inline(children)}_')
        elif kind == 'strikethrough':
            parts.append(f'-{_inline(children)}-')
        elif kind == 'codespan':
            parts.append('{{' + _escape(token['raw']) + '}}')
        elif kind == 'link':
            label: str = _inline(children) or token['attrs']['url']
            parts.append(f'[{label}|{token["attrs"]["url"]}]')
        elif kind == 'image':
            parts.append(f'!{token["attrs"]["url"]}!')
        elif kind in ('softbreak', 'linebreak'):
            parts.append('\n')
        elif kind == 'inline_html':
            parts.append(_escape(token['raw']))
        else:
            parts.append(_inline(children))
    return ''.join(parts)


def _list(token: Token, prefix: str) -> list[str]:
    marker: str = prefix + ('#' if token['attrs']['ordered'] else '*')
    lines: list[str] = []
    for item in token['children']:
        for child in item['children']:
            if child['type'] == 'list':
                lines.extend(_list(child, marker))
            elif child['type'] in ('block_text', 'paragraph'):
                lines.append(f'{marker} {_inline(child["children"])}')
            else:
                lines.append(f'{marker} {_block(child)}')
    return lines


def _table(token: Token) -> str:
    rows: list[str] = []
    for section in token['children']:
        if section['type'] == 'table_head':
            cells: list[str] = [_inline(cell['children']) for cell in section['children']]
            rows.append('||' + '||'.join(cells) + '||')
        else:
            for row in section['children']:
                cells = [_inline(cell['children']) for cell in row['children']]
                rows.append('|' + '|'.join(cells) + '|')
    return '\n'.join(rows)


def _block(token: Token) -> str:
    kind: str = token['type']
    children: list[Token] = token.get('children', [])
    if kind == 'heading':
        return f'h{token["attrs"]["level"]}. {_inline(children)}'
    if kind in ('paragraph', 'block_text'):
        return _inline(children)
    if kind == 'list':
        return '\n'.join(_list(token, ''))
    if kind == 'block_code':
        code: str = token['raw'].rstrip('\n')
        info: str = (token.get('attrs') or {}).get('info') or ''
        words: list[str] = info.split()
        language: str = words[0].lower() if words else ''
        if language in CODE_LANGUAGES:
            return f'{{code:{language}}}\n{code}\n{{code}}'
        return f'{{noformat}}\n{code}\n{{noformat}}'
    if kind == 'block_quote':
        return '{quote}\n' + _blocks(children) + '\n{quote}'
    if kind == 'table':
        return _table(token)
    if kind == 'thematic_break':
        return '----'
    if kind == 'block_html':
        return _escape(token['raw'].rstrip('\n'))
    return _blocks(children)


def _blocks(tokens: list[Token]) -> str:
    return '\n\n'.join(_block(token) for token in tokens if token['type'] != 'blank_line')


def markdown_to_wiki(markdown: str) -> str:
    '''Convert Markdown to Jira wiki markup.'''
    tokens: list[Token] = _parse(markdown)
    return _blocks(tokens)
