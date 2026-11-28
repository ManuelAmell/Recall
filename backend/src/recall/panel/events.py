"""Polling del panel: commits nuevos desde uno dado."""

import sqlite3

from pydantic import BaseModel, ConfigDict

from recall.domain.errors import NotFoundError
from recall.store import commits as commit_store
from recall.versioning import CommitSummary, list_commits

DEFAULT_RECENT = 20


class Events(BaseModel):
    """Commits (del más antiguo al más reciente) y HEAD actual."""

    model_config = ConfigDict(frozen=True)

    commits: list[CommitSummary]
    head: str | None


def events_since(conn: sqlite3.Connection, since: str | None = None) -> Events:
    """Commits posteriores a `since` en orden cronológico; sin `since`, los últimos 20."""
    if since is None:
        commits = list(reversed(list_commits(conn, limit=DEFAULT_RECENT)))
    else:
        if commit_store.get(conn, since) is None:
            raise NotFoundError(f"commit no encontrado: {since}", {"commit_id": since})
        commits = [
            CommitSummary(**c.model_dump(), ops_count=len(commit_store.ops_for_commit(conn, c.id)))
            for c in commit_store.list_since(conn, since)
        ]
    head = commit_store.head(conn)
    return Events(commits=commits, head=head.id if head else None)
