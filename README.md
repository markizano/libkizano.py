# libkizano.py

Kizano Library for the things I found very valuable in Python I can open-source.

Contains generic functions that pertain to no IP nor belong to any one organization or entity.

All code within this project is contained as-is without warranty or liability.
All code under this repository is relased to the public under the MIT License.

## Commands

Installing the package (`pip install kizano`, Python 3.12 or later) adds these commands:

- `jira_tool`: read and update Jira issues through the REST API. See the
  [jira_tool wiki page](https://github.com/markizano/libkizano.py/wiki/jira_tool).
- `jira_format`: render `jira_tool get` output as readable text. See the
  [jira_format wiki page](https://github.com/markizano/libkizano.py/wiki/jira_format).
- `log`: send stdin lines to syslog and stderr with ISO 8601 timestamps. Set `NO_STDERR` to leave
  out stderr.

## Configuration

`jira_tool` reads `/etc/kizano/config.yml`, then `~/.config/kizano/config.yml` over it. The file
holds credentials, so run `chmod 0600` on it and make the user that runs `jira_tool` its owner.

```yaml
atlassian:
  email: <account email>
  base_url: https://<site>.atlassian.net/
  api_url: https://api.atlassian.com/ex/jira/<cloud ID>
  api_key: <API token>
  # Only `jira_tool set-avatar` needs this organization admin API key.
  admin_token: <admin API key>
```

To load another project's config, set `KIZANO_PROJECT` to its directory name. It defaults to
`kizano`, and it applies to every program that calls `getConfig()`. For example, this command reads
`/etc/kizano-agent-runner/config.yml`, then `~/.config/kizano-agent-runner/config.yml` over it:

```bash
KIZANO_PROJECT=kizano-agent-runner jira_tool get KIZANO-123
```

Use a plain directory name, and don't set the variable to an empty value.

For the keys and the API token scopes, see the
[jira_tool wiki page](https://github.com/markizano/libkizano.py/wiki/jira_tool#configuration).

## Logging

`getLogger(name)` logs to stderr and to syslog. On Linux and macOS it finds the local syslog socket,
including the systemd journal's. Without one, it logs only to stderr. Pass `use_syslog=False` to
turn syslog off.

| Variable    | Default | Description                                                        |
| ----------- | ------- | ------------------------------------------------------------------ |
| `LOG_LEVEL` | `DEBUG` | Lowest level to log                                                |
| `LOG_HOST`  | N/A     | Send syslog messages to this host instead of the local socket      |
| `LOG_PORT`  | `514`   | Port on `LOG_HOST`                                                 |
| `LOG_PROTO` | `UDP`   | `UDP` or `TCP`                                                     |

If `LOG_HOST` is `localhost`, the local socket is used and the port and protocol are ignored.
Messages to a log host aren't encrypted.
