# libkizano.py agent rules

These rules apply to this repo on top of the global `~/.opencode/AGENTS.md`.

## Layout

- Package source lives in `lib/kizano/`. Tests live in `tests/`.
- Console commands are declared in `pyproject.toml` under `[project.scripts]`. Don't add scripts
  to `bin/`.
- The version comes from Git tags through setuptools-scm. Don't edit or commit
  `lib/kizano/_version.py`; the build generates it.
- Docs live in the GitHub wiki, a separate repo cloned at
  `/home/markizano/git/markizano/libkizano.py.wiki`. CLI help text links to its pages.

## Commands

Run every command from the repo root.

- Install with dev dependencies: `uv sync`
- Run the tests: `uv run pytest`
- Build the package: `uv build`

## Python

- Target Python 3.12 or later.
- Annotate every function signature. Give structured data a named type (`TypedDict`,
  `dataclass`) defined in the module that owns it, instead of bare `dict` or `Any`.
- Use 4-space indentation.
- Get loggers with `kizano.logger.getLogger(__name__)`. Errors go to stderr.
- Never log, print, or put into an exception message a credential, a token, or an
  `Authorization` header. When you report an HTTP error, print only the status code, the URL, and
  the server's error messages.
- Jira credentials come only from the `ATLASSIAN_BASE_URL`, `ATLASSIAN_EMAIL`, and
  `ATLASSIAN_API_KEY` environment variables.

## Tests

- Use pytest. Prefer one flow test per command or public function over coverage of internals.
- The default test run makes no network calls. Tests that call a real Jira site are skipped
  unless `ATLASSIAN_BASE_URL`, `ATLASSIAN_EMAIL`, `ATLASSIAN_API_KEY`, and `JIRA_TOOL_TEST_KEY` are
  set.

## Releases

- Mark tags and publishes releases. Don't create or push tags, and don't change version numbers.
