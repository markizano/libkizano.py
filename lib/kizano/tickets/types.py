'''
Named types for the Jira client and the jira_tool and jira_format commands.

TicketSummary is the JSON contract that `jira_tool get` prints and `jira_format` reads. Every
string field that Jira leaves unset holds NA instead of null, so shell consumers can compare
strings without null checks.
'''
from dataclasses import dataclass, field
from typing import Any, TypedDict

NA: str = 'N/A'

# Raw JSON object as Jira returns it. Only the summary builder reads these.
JsonObject = dict[str, Any]


class AtlassianConfig(TypedDict, total=False):
    '''
    The `atlassian` section of config.yml. A scoped token works only through api.atlassian.com, so
    api_url can differ from base_url.
    '''

    email: str
    base_url: str     # site address that people open in a browser; jira_tool doesn't read it
    api_url: str      # where the REST API answers
    api_key: str
    admin_token: str  # organization admin API key; only `jira_tool set-avatar` reads it


@dataclass(frozen=True)
class JiraCredentials:
    '''Connection settings for one Jira Cloud site.'''

    api_url: str
    email: str
    # repr=False keeps the token out of logs and tracebacks that print this object.
    api_key: str = field(repr=False)


class SubtaskSummary(TypedDict):
    key: str
    summary: str
    status: str
    agent_model: str   # option value, or NA when unset
    agent_effort: str  # option value, or NA when unset


class CommentSummary(TypedDict):
    author: str   # display name
    created: str  # ISO 8601, as Jira returns it
    body: str     # wiki markup, as the v2 API returns it


class AttachmentSummary(TypedDict):
    id: str
    filename: str
    size: int
    mime_type: str
    created: str


class LinkSummary(TypedDict):
    relation: str  # from this issue's side, e.g. "blocks", "is blocked by"
    key: str
    summary: str
    status: str


class TicketSummary(TypedDict):
    key: str
    summary: str
    status: str
    issue_type: str
    parent: str        # parent key, or NA
    sprint: str        # active sprint name, or NA
    agent_model: str   # NA when unset
    agent_effort: str  # NA when unset
    assignee: str      # display name, or NA
    reporter: str      # display name, or NA
    labels: list[str]
    description: str   # wiki markup, or NA
    links: list[LinkSummary]
    comments: list[CommentSummary]
    attachments: list[AttachmentSummary]
    subtasks: list[SubtaskSummary]  # ascending key order
