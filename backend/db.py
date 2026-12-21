"""Local workspace. Timestamps are Unix milliseconds, IDs are opaque strings."""

import os
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    event,
    func,
    select,
)
from sqlalchemy import Column as Col

ROOT = Path(__file__).resolve().parents[1]
HOME = (
    Path(os.environ.get("O3LINK_HOME", Path.home() / "Library/Application Support/o3link"))
    .expanduser()
    .resolve()
)
HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
PATH = HOME / "o3link.sqlite"
engine = create_engine("sqlite:///" + str(PATH), connect_args={"timeout": 10})


@event.listens_for(engine, "connect")
def configure(conn, record):
    conn.execute("pragma foreign_keys=on")
    conn.execute("pragma journal_mode=wal")


def now():
    return int(time.time() * 1000)


def uid():
    return uuid4().hex


def pk():
    return Col("id", String, primary_key=True, default=uid)


def fk(name, table, optional=False, pk=False):
    return Col(name, String, ForeignKey(table + ".id"), nullable=optional, primary_key=pk)


def text(name, default=""):
    return Col(name, String, nullable=False, default=default)


def flag(name):
    return Col(name, Boolean, nullable=False, default=False)


def timestamps():
    return [
        Col("created_at", Integer, default=now),
        Col("updated_at", Integer, default=now, onupdate=now),
    ]


md = MetaData()
projects = Table(
    "projects",
    md,
    pk(),
    Col("slug", String, nullable=False, unique=True, index=True, server_default=""),
    text("name"),
    text("color"),
    text("icon"),
    text("gmail_query"),
    text("category", "Work"),
    Col("position", Integer, default=0),
    Col("archived_at", Integer),
    *timestamps(),
)
wa_chats = Table(
    "whatsapp_chats",
    md,
    Col("store", String, primary_key=True),
    Col("jid", String, primary_key=True),
    Col("slug", String, nullable=False, unique=True, index=True, server_default=""),
    fk("project_id", "projects", True),
    text("title"),
    text("notes"),
)
wa_stars = Table(
    "whatsapp_stars",
    md,
    Col("store", String, primary_key=True),
    Col("jid", String, primary_key=True),
    Col("mid", String, primary_key=True),
    Col("created_at", Integer, default=now),
)
tracks = Table(
    "tracks",
    md,
    pk(),
    fk("project_id", "projects"),
    Col("slug", String, nullable=False, unique=True, index=True, server_default=""),
    text("name"),
    text("normalized"),
    text("color"),
    Col("position", Integer, default=0),
    *timestamps(),
    UniqueConstraint("project_id", "normalized"),
)
convos = Table(
    "conversations",
    md,
    pk(),
    Col("slug", String, nullable=False, unique=True, index=True, server_default=""),
    fk("project_id", "projects", True),
    flag("project_manually_assigned"),
    fk("track_id", "tracks", True),
    Col("personal_title", String),
    text("notes"),
    Col("priority", Integer),
    Col("reply_later_since", Integer),
    Col("waiting_since", Integer),
    Col("waiting_reference_message_id", String, ForeignKey("gmail_messages.id", use_alter=True)),
    *timestamps(),
)
tasks = Table(
    "task_refs",
    md,
    pk(),
    fk("project_id", "projects", True),
    text("source"),
    text("external_id"),
    text("title"),
    text("url"),
    *timestamps(),
    UniqueConstraint("project_id", "source", "external_id"),
)
refs = Table(
    "conversation_tasks",
    md,
    fk("conversation_id", "conversations", pk=True),
    fk("task_id", "task_refs", pk=True),
    Col("created_at", Integer, default=now),
)
links = Table(
    "conversation_links",
    md,
    pk(),
    fk("conversation_id", "conversations"),
    text("title"),
    text("url"),
    Col("created_at", Integer, default=now),
)
reminders = Table(
    "reminders",
    md,
    fk("conversation_id", "conversations", pk=True),
    Col("due_at", Integer, nullable=False),
    text("purpose"),
    *timestamps(),
)
settings = Table("settings", md, Col("key", String, primary_key=True), Col("value", JSON))
accounts = Table(
    "gmail_accounts",
    md,
    pk(),
    Col("email", String, unique=True, nullable=False),
    Col("aliases", JSON, default=list),
    text("credential_key"),
    text("history_id"),
    Col("last_sync_at", Integer),
    Col("last_full_sync_at", Integer),
    Col("photos_synced_at", Integer),  # null when disconnected, zero before first sync
    Col("created_at", Integer, default=now),
)
sender_icons = Table(
    "sender_icons",
    md,
    Col("domain", String, primary_key=True),
    Col("data", LargeBinary),
    Col("refresh_at", Integer, nullable=False),
)
photos = Table(
    "contact_photos",
    md,
    pk(),
    fk("account_id", "gmail_accounts"),
    text("email"),
    text("url"),
    Col("mime", String),
    Col("data", LargeBinary),
    UniqueConstraint("account_id", "email"),
)
threads = Table(
    "gmail_threads",
    md,
    pk(),
    fk("account_id", "gmail_accounts"),
    fk("conversation_id", "conversations"),
    text("external_id"),
    text("original_subject"),
    text("history_id"),
    Col("last_message_at", Integer),
    Col("last_sent_at", Integer),
    Col("message_count", Integer),
    Col("unread_count", Integer),
    flag("in_inbox"),
    Col("snoozed", Boolean),
    Col("has_attachments", Boolean),
    Col("calendar_hint", Boolean),
    Col("search_cached_at", Integer),
    Col("workspace_until", Integer),
    Col("last_synced_at", Integer),
    Col("last_accessed_at", Integer),
    Col("unavailable_at", Integer),
    UniqueConstraint("account_id", "external_id"),
    UniqueConstraint("conversation_id"),
    UniqueConstraint("id", "account_id"),
)
messages = Table(
    "gmail_messages",
    md,
    pk(),
    Col("slug", String, nullable=False, unique=True, index=True, server_default=""),
    Col("thread_id", String, nullable=False, index=True),
    fk("account_id", "gmail_accounts"),
    text("external_id"),
    text("rfc_message_id"),
    text("in_reply_to"),
    Col("reference_ids", JSON),
    text("subject"),
    text("sender_email"),
    text("sender_name"),
    Col("recipients", JSON),
    Col("internal_date", Integer),
    Col("sent_at", Integer),
    Col("labels", JSON),
    Col("attachments", JSON),
    Col("gone", Boolean, default=False),
    UniqueConstraint("account_id", "external_id"),
    ForeignKeyConstraint(["thread_id", "account_id"], ["gmail_threads.id", "gmail_threads.account_id"]),
)
stars = Table(
    "message_stars",
    md,
    fk("message_id", "gmail_messages", pk=True),
    Col("created_at", Integer, default=now),
)
content = Table(
    "message_content",
    md,
    fk("message_id", "gmail_messages", pk=True),
    text("html"),
    text("plain_text"),
    Col("event", JSON),
    Col("fetched_at", Integer, default=now),
    Col("last_accessed_at", Integer, default=now),
)


def rows(c, table):
    return [dict(r) for r in c.execute(select(table)).mappings()]


def backup():
    if not PATH.exists():
        return
    folder = HOME / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    dst = folder / f"{now()}.sqlite"
    with sqlite3.connect(PATH) as src, sqlite3.connect(dst) as out:
        src.backup(out)
    for old in sorted(folder.glob("*.sqlite"))[:-7]:
        old.unlink()


def migrate():
    cfg = Config(str(ROOT / "alembic.ini"))
    if PATH.exists():
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        with engine.connect() as c:
            version = MigrationContext.configure(c).get_current_revision()
        if version != ScriptDirectory.from_config(cfg).get_current_head() or not any(
            time.time() - x.stat().st_mtime < 86400 for x in (HOME / "backups").glob("*.sqlite")
        ):
            backup()
    command.upgrade(cfg, "head")


def organized():
    """SQL predicate on a conversations/gmail_threads join. Automatic projects alone do not count."""
    a = convos.c
    return (
        a.project_manually_assigned
        | a.track_id.is_not(None)
        | a.priority.is_not(None)
        | a.personal_title.is_not(None)
        | (a.notes != "")
        | a.waiting_since.is_not(None)
        | a.waiting_reference_message_id.is_not(None)
        | a.reply_later_since.is_not(None)
        | a.id.in_(select(refs.c.conversation_id))
        | a.id.in_(select(links.c.conversation_id))
        | a.id.in_(select(reminders.c.conversation_id))
        | threads.c.id.in_(select(messages.c.thread_id).join(stars, stars.c.message_id == messages.c.id))
    )


def in_workspace():
    t = threads.c
    return (
        organized()
        | t.in_inbox
        | t.snoozed.is_(True)
        | (t.search_cached_at.is_(None) & (t.workspace_until.is_(None) | (t.workspace_until > now())))
    )


def expire_search(c, cutoff):
    # Only remove disposable records first seen in search. Lock before checking for edits.
    c.exec_driver_sql("BEGIN IMMEDIATE")
    t = threads.c
    expired = (
        select(t.id, t.conversation_id)
        .join(convos)
        .where(
            t.search_cached_at < cutoff, func.coalesce(t.last_accessed_at, 0) < cutoff, ~in_workspace()
        )
    )
    for tid, cid in c.execute(expired).all():
        mids = select(messages.c.id).where(messages.c.thread_id == tid)
        c.execute(content.delete().where(content.c.message_id.in_(mids)))
        c.execute(messages.delete().where(messages.c.thread_id == tid))
        c.execute(threads.delete().where(t.id == tid))
        c.execute(convos.delete().where(convos.c.id == cid))


BODY_LIMIT = 150_000_000


def content_size():
    return func.length(content.c.html.cast(LargeBinary)) + func.length(
        content.c.plain_text.cast(LargeBinary)
    )


def evict(c, limit=BODY_LIMIT):
    size = content_size()
    total = 0
    stale = []
    for key, n in c.execute(
        select(content.c.message_id, size).order_by(content.c.last_accessed_at.desc())
    ):
        total += n
        if total > limit:
            stale.append(key)
    if stale:
        c.execute(content.delete().where(content.c.message_id.in_(stale)))


if __name__ == "__main__":
    import sys

    migrate()
    if sys.argv[1:] == ["clear-cache"]:
        with engine.begin() as c:
            c.execute(content.delete())
    elif sys.argv[1:] == ["backup"]:
        backup()
