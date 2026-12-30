# Changelog

## Unreleased

### Added

- `getLogger()` sends syslog messages to the host in `LOG_HOST` instead of the local socket.
  `LOG_PORT` (default `514`) and `LOG_PROTO` (`UDP` or `TCP`, default `UDP`) set how. If `LOG_HOST`
  is `localhost`, all three are ignored.

### Changed

- `getLogger()` skips syslog when `LOG_HOST` isn't set and the machine has no local syslog socket
  (`/dev/log`, or `/var/run/syslog` on macOS). It no longer falls back to UDP on localhost port 514,
  where messages disappeared unless something was listening. `use_syslog=False` still turns syslog
  off everywhere.

### Fixed

- Syslog works on systemd and macOS. Both listen on a datagram socket, but `getLogger()` tried only
  a stream socket, so each message printed an error to stderr and never arrived.
- Syslog and stderr get all of a message that is over syslog's size limit, about 64 KB, or 2 KB on
  macOS. Before, syslog lost the last piece and stderr got only one of the pieces. The limit now
  counts bytes, so messages with non-ASCII text are split correctly too.
- The `log` command removes only stderr for `NO_STDERR`, whether or not syslog is available.

## 1.3.0

### Breaking changes

- `jira_tool` reads its credentials from the `atlassian` section of `/etc/kizano/config.yml` and
  `~/.config/kizano/config.yml` through `getConfig()`. It no longer reads any `ATLASSIAN_*`
  environment variable:

  | 1.2.0                   | 1.3.0                   |
  | ----------------------- | ----------------------- |
  | `ATLASSIAN_API_URL`     | `atlassian.api_url`     |
  | `ATLASSIAN_EMAIL`       | `atlassian.email`       |
  | `ATLASSIAN_API_KEY`     | `atlassian.api_key`     |
  | `ATLASSIAN_ADMIN_TOKEN` | `atlassian.admin_token` |

  `atlassian.base_url` holds the site address for links. `jira_tool` doesn't read it.
- `credentials_from_env()` is now `credentials_from_config()`, `admin_token_from_env()` is now
  `admin_token_from_config()`, and `JiraCredentials.base_url` is now `JiraCredentials.api_url`.

### Added

- The `KIZANO_PROJECT` environment variable, which sets the name of the config directory that
  `getConfig()` reads. It defaults to `kizano`.
- `Config.getConfigFiles()`, which lists the files that `getConfig()` reads.

### Fixed

- `getConfig()` no longer logs parts of a config file that it can't parse or merge, because they
  can hold credentials. It logs the error type and position as a warning.
- `getConfig()` works when `HOME` isn't set.

## 1.2.0

### Breaking changes

- `jira_tool` reads the API address from `ATLASSIAN_API_URL`. It no longer reads
  `ATLASSIAN_BASE_URL`, which is free to hold the site address for links.

## 1.1.0

### Added

- `jira_tool` with the `get`, `transition`, `comment`, `attach`, and `download` subcommands.
- `jira_format`, which renders `jira_tool get` output as text.
- `kizano.tickets.format_ticket()`, `get_ticket_summary()`, and `markdown_to_wiki()`.
- `jira_tool set-avatar`, which sets a service account's avatar through an internal Atlassian
  Administration endpoint (unsupported; see JRACLOUD-97763). It reads `ATLASSIAN_ADMIN_TOKEN`.

### Breaking changes

- Requires Python 3.12 or later.
- `kizano.tickets` is now a package built on `requests`. The `jira` (python-jira) dependency, the
  `Ticket` class, and `getAtlassianSecrets()` are removed.
- Jira credentials come from `ATLASSIAN_BASE_URL`, `ATLASSIAN_EMAIL`, and `ATLASSIAN_API_KEY`.
  The old `ATLASSIAN_URL`, `ATLASSIAN_USER`, and `ATLASSIAN_TOKEN` variables are no longer read.
- Tests run with pytest instead of nose.
