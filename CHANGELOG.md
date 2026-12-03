# Changelog

## Unreleased

### Added

- `jira_tool` with the `get`, `transition`, `comment`, `attach`, and `download` subcommands.
- `jira_format`, which renders `jira_tool get` output as text.
- `kizano.tickets.format_ticket()`, `get_ticket_summary()`, and `markdown_to_wiki()`.

### Breaking changes

- Requires Python 3.12 or later.
- `kizano.tickets` is now a package built on `requests`. The `jira` (python-jira) dependency, the
  `Ticket` class, and `getAtlassianSecrets()` are removed.
- Jira credentials come from `ATLASSIAN_BASE_URL`, `ATLASSIAN_EMAIL`, and `ATLASSIAN_API_KEY`.
  The old `ATLASSIAN_URL`, `ATLASSIAN_USER`, and `ATLASSIAN_TOKEN` variables are no longer read.
- Tests run with pytest instead of nose.
