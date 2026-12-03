from kizano.tickets.wiki import markdown_to_wiki

# Tilde fences, so this file can sit inside a backtick-fenced Markdown block.
FAILURE_REPORT: str = '''# Run failed

Run **failed** at `step 3` for KIZANO-225; see [the log](https://example.com/run/1).
Retry with --force, not *later*.

- checked out `KIZANO-225`
- tests:
  - unit passed
  - e2e ~~skipped~~ failed
1. first
2. second

~~~bash
npm run test:web
~~~

~~~
plain {output}
~~~

> quoted

| step | result |
|---|---|
| lint | ok |

---
'''

EXPECTED: str = '''h1. Run failed

Run *failed* at {{step 3}} for KIZANO-225; see [the log|https://example.com/run/1].
Retry with \\-\\-force, not _later_.

* checked out {{KIZANO-225}}
* tests:
** unit passed
** e2e -skipped- failed

# first
# second

{code:bash}
npm run test:web
{code}

{noformat}
plain {output}
{noformat}

{quote}
quoted
{quote}

||step||result||
|lint|ok|

----'''


def test_failure_report_converts_to_wiki_markup() -> None:
    assert markdown_to_wiki(FAILURE_REPORT) == EXPECTED


def test_plain_text_special_characters_are_escaped() -> None:
    assert markdown_to_wiki('use {braces} [here] a|b !x! jira_tool') == \
        'use \\{braces\\} \\[here\\] a\\|b \\!x\\! jira\\_tool'
