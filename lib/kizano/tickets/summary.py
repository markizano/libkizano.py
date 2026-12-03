'''
Builds a TicketSummary, the JSON contract of `jira_tool get`, from Jira's REST responses.

Custom fields are found by display name, not by ID: team-managed projects can each define their
own "Agent Model" field, so one name can map to several IDs on the same site.
'''
from typing import Any

from kizano.tickets.client import JiraClient
from kizano.tickets.types import (
    NA,
    AttachmentSummary,
    CommentSummary,
    JsonObject,
    LinkSummary,
    SubtaskSummary,
    TicketSummary,
)

AGENT_MODEL_FIELD: str = 'Agent Model'
AGENT_EFFORT_FIELD: str = 'Agent Effort'
SPRINT_FIELD: str = 'Sprint'

BASE_FIELDS: list[str] = [
    'summary', 'status', 'issuetype', 'parent', 'assignee', 'reporter', 'labels',
    'description', 'issuelinks', 'attachment',
]
SUBTASK_FIELDS: list[str] = ['summary', 'status']


def _text(value: Any) -> str:
    '''A non-empty string as is; anything else as NA.'''
    return value if isinstance(value, str) and value else NA


def _name(value: Any, key: str = 'name') -> str:
    '''A named Jira object (status, issue type) as its name, or NA.'''
    return _text(value.get(key)) if isinstance(value, dict) else NA


def _option(fields: JsonObject, field_ids: list[str]) -> str:
    '''The first set select-option value among field_ids, or NA.'''
    for field_id in field_ids:
        value: Any = fields.get(field_id)
        if isinstance(value, dict) and value.get('value'):
            return str(value['value'])
    return NA


def _active_sprint(fields: JsonObject, field_ids: list[str]) -> str:
    for field_id in field_ids:
        sprints: Any = fields.get(field_id)
        if not isinstance(sprints, list):
            continue
        for sprint in sprints:
            if isinstance(sprint, dict) and sprint.get('state') == 'active':
                return _text(sprint.get('name'))
    return NA


def _links(fields: JsonObject) -> list[LinkSummary]:
    links: list[LinkSummary] = []
    for link in fields.get('issuelinks') or []:
        # A link holds outwardIssue when this issue is the inward side, and the reverse.
        if 'outwardIssue' in link:
            other: JsonObject = link['outwardIssue']
            relation: str = link['type']['outward']
        else:
            other = link['inwardIssue']
            relation = link['type']['inward']
        other_fields: JsonObject = other.get('fields', {})
        links.append(LinkSummary(
            relation=relation,
            key=other['key'],
            summary=_text(other_fields.get('summary')),
            status=_name(other_fields.get('status')),
        ))
    return links


def _comments(raw: list[JsonObject]) -> list[CommentSummary]:
    return [
        CommentSummary(
            author=_name(comment.get('author'), 'displayName'),
            created=_text(comment.get('created')),
            body=_text(comment.get('body')),
        )
        for comment in raw
    ]


def _attachments(fields: JsonObject) -> list[AttachmentSummary]:
    return [
        AttachmentSummary(
            id=str(item['id']),
            filename=_text(item.get('filename')),
            size=int(item.get('size') or 0),
            mime_type=_text(item.get('mimeType')),
            created=_text(item.get('created')),
        )
        for item in fields.get('attachment') or []
    ]


def get_ticket_summary(client: JiraClient, key: str) -> TicketSummary:
    '''Read one issue, its comments and its subtasks into a TicketSummary.'''
    names: dict[str, list[str]] = client.field_ids_by_name()
    model_ids: list[str] = names.get(AGENT_MODEL_FIELD, [])
    effort_ids: list[str] = names.get(AGENT_EFFORT_FIELD, [])
    sprint_ids: list[str] = names.get(SPRINT_FIELD, [])

    issue: JsonObject = client.get_issue(key, BASE_FIELDS + model_ids + effort_ids + sprint_ids)
    fields: JsonObject = issue['fields']
    issue_key: str = issue['key']

    # The key comes back from Jira, so it's safe to put into JQL.
    raw_subtasks: list[JsonObject] = client.search_jql(
        f'parent = {issue_key} ORDER BY key ASC', SUBTASK_FIELDS + model_ids + effort_ids,
    )
    subtasks: list[SubtaskSummary] = [
        SubtaskSummary(
            key=item['key'],
            summary=_text(item['fields'].get('summary')),
            status=_name(item['fields'].get('status')),
            agent_model=_option(item['fields'], model_ids),
            agent_effort=_option(item['fields'], effort_ids),
        )
        for item in raw_subtasks
    ]

    parent: Any = fields.get('parent')
    return TicketSummary(
        key=issue_key,
        summary=_text(fields.get('summary')),
        status=_name(fields.get('status')),
        issue_type=_name(fields.get('issuetype')),
        parent=_text(parent.get('key')) if isinstance(parent, dict) else NA,
        sprint=_active_sprint(fields, sprint_ids),
        agent_model=_option(fields, model_ids),
        agent_effort=_option(fields, effort_ids),
        assignee=_name(fields.get('assignee'), 'displayName'),
        reporter=_name(fields.get('reporter'), 'displayName'),
        labels=list(fields.get('labels') or []),
        description=_text(fields.get('description')),
        links=_links(fields),
        comments=_comments(client.get_comments(issue_key)),
        attachments=_attachments(fields),
        subtasks=subtasks,
    )
