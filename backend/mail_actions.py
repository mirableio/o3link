"""Explicit Gmail label edits with short-lived, message-specific undo."""

import secrets
import time
from threading import Lock
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from . import auth, gmail
from . import conversations as cv
from . import db as d


class Command(BaseModel, extra="forbid"):
    action: Literal["read", "unread", "unread_from", "archive", "inbox", "undo"]
    message_ids: list[str]
    message_id: str = ""
    token: str = ""
    automatic: bool = False


lock = Lock()
undos = {}


def apply(cid, command):
    with lock:
        with d.engine.connect() as c:
            t = c.execute(select(d.threads).where(d.threads.c.conversation_id == cid)).first()
            if not t:
                raise HTTPException(404, "Conversation unavailable.")
            if command.automatic:
                enabled = c.scalar(select(d.settings.c.value).where(d.settings.c.key == "read_on_open"))
                if command.action != "read" or enabled is False:
                    raise HTTPException(409, "Marking as read on open is disabled.")
            m = d.messages.c
            # Resolve only local IDs belonging to this thread. Preserve the order
            # captured at click time even if sync has since inserted a reply.
            external = dict(
                c.execute(select(m.id, m.external_id).where(m.thread_id == t.id)).tuples().all()
            )
            targets = command.message_ids
            if command.action == "unread":
                targets = targets[-1:]
            elif command.action == "unread_from":
                if command.message_id not in targets:
                    raise HTTPException(409, "Message unavailable.")
                targets = targets[targets.index(command.message_id) :]
            displayed = {external[mid] for mid in targets if mid in external}
        account = gmail.get_account(t.account_id)
        if not auth.writable(account):
            raise HTTPException(403, "Enable Gmail actions in Settings.")
        try:
            return change(auth.service(account).users(), account, t.external_id, cid, displayed, command)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                502, "Couldn’t confirm the change. Check Gmail or reconnect in Settings."
            ) from None


def change(users, account, tid, cid, displayed, cmd):
    def fetch():
        return gmail.run(users.threads().get(userId="me", id=tid, format="metadata"))

    for key in list(undos):
        if undos[key][0] < time.monotonic():
            del undos[key]
    data = fetch()
    messages = data["messages"]
    labels = {m["id"]: set(m.get("labelIds", [])) for m in messages}
    ids = [mid for mid, v in labels.items() if not v.intersection({"DRAFT", "SPAM", "TRASH"})]
    if cmd.action == "undo":
        previous = undos.get(cmd.token)
        if not previous or previous[1] != cid:
            raise HTTPException(409, "Undo expired.")
        _, _, label, add, changed = previous
        ids = [mid for mid in ids if mid in changed]
    else:
        # Moving to Inbox is intentionally thread-wide. All other actions
        # leave new replies alone, including replies with older timestamps.
        if cmd.action != "inbox":
            ids = [mid for mid in ids if mid in displayed]
        label = "INBOX" if cmd.action in ("inbox", "archive") else "UNREAD"
        add = cmd.action not in ("read", "archive")
    ids = [mid for mid in ids if (label in labels[mid]) != add]
    token = None
    pending = False
    if ids:
        body = {"ids": ids, ("addLabelIds" if add else "removeLabelIds"): [label]}
        users.messages().batchModify(userId="me", body=body).execute(num_retries=0)
        if cmd.action != "undo" and not cmd.automatic:
            token = secrets.token_urlsafe(20)
            undos[token] = (time.monotonic() + 30, cid, label, not add, ids)
        try:
            data = fetch()
        except Exception:
            # Gmail accepted the change. Retain the old revision for reconciliation.
            pending = True
            for msg in messages:
                if msg["id"] in ids:
                    old = labels[msg["id"]]
                    msg["labelIds"] = list(old | {label} if add else old - {label})
    if cmd.action == "undo":
        undos.pop(cmd.token, None)
    gmail.persist(account, {tid: data})
    with d.engine.connect() as c:
        rows = cv.summaries(c, [cid])
    return dict(row=rows[0] if rows else None, undo=token, pending=pending)
