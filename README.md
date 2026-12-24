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
- `log`: send stdin lines to syslog with ISO 8601 timestamps.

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
