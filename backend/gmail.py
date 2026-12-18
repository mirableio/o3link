"""One poller per connected mailbox. Transactions never wait on Google."""

import asyncio
import json
import logging
import re
import time
from collections import OrderedDict, defaultdict, deque
from threading import Lock

from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from . import auth, reader
from . import db as d
from .slugs import mail_slug

log = logging.getLogger(__name__)
status = {}
locks = defaultdict(Lock)
revision = d.now()
WINDOW = 30 * 86400000
BASE = "(in:inbox OR (in:sent newer_than:30d) OR in:snoozed)"


def touch():
    global revision
    revision += 1


def run(request):
    return request.execute(num_retries=2)


def get_account(aid):
    with d.engine.connect() as c:
        return dict(c.execute(select(d.accounts).where(d.accounts.c.id == aid)).mappings().one())


# Per-account sync lock serializes access. Reserve headroom for interactive
# reads, search, list calls and retries under Gmail's 6,000 unit/minute limit.
usage = defaultdict(deque)


def reserve(aid, cost):
    window = usage[aid]
    while True:
        now = time.monotonic()
        while window and window[0][0] <= now:
            window.popleft()
        if sum(n for _, n in window) + cost <= 4200:
            window.append((now + 61, cost))
            return True
        time.sleep(window[0][0] - now)


def failure(exc, stage):
    if isinstance(exc, RefreshError):
        return "Reconnect Gmail in Settings"
    if not isinstance(exc, HttpError):
        return f"{stage} failed ({type(exc).__name__}). Retrying automatically."
    # HttpError strings include the request URI. Keep only a machine reason.
    try:
        reason = json.loads(exc.content)["error"]["errors"][0]["reason"]
        if not isinstance(reason, str) or not re.fullmatch(r"[a-zA-Z_]{1,64}", reason):
            reason = ""
    except ValueError, TypeError, KeyError, IndexError:
        reason = ""
    code = exc.status_code
    details = f"HTTP {code}" + (f" · {reason}" if reason else "")
    if code == 429 or reason in ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"):
        return f"Gmail rate limit during {stage} ({details}). Retrying automatically."
    return f"Gmail {stage} failed ({details}). Retrying automatically."


def batches(api, ids, sync_account=None):
    ids = sorted(ids)
    for i in range(0, len(ids), 15):
        if sync_account:
            reserve(sync_account, 40 * len(ids[i : i + 15]))
        ok = {}
        errors = []

        def collect(key, data, error, ok=ok, errors=errors):
            if error and getattr(error, "status_code", 0) != 404:
                errors.append(error)
            else:
                ok[key] = data

        batch = api.new_batch_http_request(callback=collect)
        for tid in ids[i : i + 15]:
            batch.add(
                api.users().threads().get(userId="me", id=tid, format="metadata"),
                request_id=tid,
            )
        batch.execute()
        if errors:
            raise errors[0]
        yield ok


def list_page(api, q, page=None, size=100):
    return run(
        api.users()
        .threads()
        .list(
            userId="me",
            q=q,
            pageToken=page,
            maxResults=size,
            fields="threads(id,historyId),nextPageToken",
        )
    )


def find_ids(api, q, versions=None):
    ids = set()
    token = None
    while True:
        res = list_page(api, q, token, 500)
        for t in res.get("threads", []):
            ids.add(t["id"])
            if versions is not None and t.get("historyId"):
                versions[t["id"]] = t["historyId"]
        token = res.get("nextPageToken")
        if not token:
            return ids


def changes(api, cursor):
    ids = set()
    page = None
    while True:
        result = run(api.users().history().list(userId="me", startHistoryId=cursor, pageToken=page))
        for event in result.get("history", []):
            for change in ("messagesAdded", "messagesDeleted", "labelsAdded", "labelsRemoved"):
                ids.update(
                    x["message"]["threadId"] for x in event.get(change, []) if "threadId" in x["message"]
                )
        page = result.get("nextPageToken")
        if not page:
            return ids, result["historyId"]


def outgoing(m, aliases):
    return "SENT" in m["labels"] or m["sender_email"] in aliases


def self_only(m, aliases):
    people = [p["email"] for group in m["recipients"].values() for p in group]
    return bool(people) and outgoing(m, aliases) and all(p in aliases for p in people)


def summarize_thread(ms, aliases):
    active = [m for m in ms if not {"DRAFT", "TRASH", "SPAM"}.intersection(m["labels"])]
    return {
        "last_message_at": max((m["internal_date"] for m in active), default=0),
        "last_sent_at": max((m["internal_date"] for m in active if outgoing(m, aliases)), default=None),
        "message_count": len(active),
        "unread_count": sum("UNREAD" in m["labels"] for m in active),
        "in_inbox": any("INBOX" in m["labels"] for m in active),
        "has_attachments": True
        if any(m["attachments"] for m in active)
        else (None if any(m["attachments"] is None for m in active) else False),
    }


def store_content(c, mid, body):
    c.execute(
        insert(d.content)
        .values(message_id=mid, **body)
        .on_conflict_do_update(
            index_elements=["message_id"],
            set_={**body, "last_accessed_at": d.now(), "fetched_at": d.now()},
        )
    )


def insert_mail(c, table, **values):
    # Only retry a URL collision. Other constraints should still raise.
    stmt = insert(table).values(**values).on_conflict_do_nothing(index_elements=["slug"])
    while True:
        if c.execute(stmt.values(slug=mail_slug())).rowcount:
            return


def ingest(c, account, tid, data, project=None, snoozed=None, full=False, search_hit=False):
    t, m = d.threads, d.messages
    aid = account["id"]
    old = c.execute(select(t).where(t.c.account_id == aid, t.c.external_id == tid)).mappings().first()
    if not data or not data.get("messages"):
        if old:
            c.execute(
                t.update()
                .where(t.c.id == old.id)
                .values(unavailable_at=d.now(), in_inbox=False, snoozed=False)
            )
        return None
    history = data.get("historyId", "")
    if old and history and old.history_id and int(old.history_id) > int(history):
        return old.conversation_id
    cid = old.conversation_id if old else d.uid()
    key = old.id if old else d.uid()
    if not old:
        insert_mail(c, d.convos, id=cid, project_id=project)
        c.execute(t.insert().values(id=key, conversation_id=cid, external_id=tid, account_id=aid))
    elif project:
        cv = d.convos.c
        c.execute(
            d.convos.update()
            .where(cv.id == cid, cv.project_id.is_(None), ~cv.project_manually_assigned)
            .values(project_id=project)
        )
    previous = {r.external_id: r for r in c.execute(select(m).where(m.c.thread_id == key)).mappings()}
    ms = []
    for message in data["messages"]:
        body = reader.bodies(message["payload"]) if full else None
        values = reader.metadata(message, body["html"] if body else "")
        prior = previous.pop(message["id"], None)
        mid = prior.id if prior else d.uid()
        if not full:
            values["attachments"] = prior.attachments if prior else None
        if prior:
            c.execute(m.update().where(m.c.id == mid).values(**values))
        else:
            insert_mail(c, m, **values, id=mid, thread_id=key, account_id=aid)
        if body:
            store_content(c, mid, body)
            remember_inline(mid, message["payload"])
        ms.append(values)
    if previous:
        c.execute(m.update().where(m.c.id.in_([x.id for x in previous.values()])).values(gone=True))
    # A sender alias alone is insufficient evidence that the user replied.
    reply_at = max(
        (
            m["internal_date"]
            for m in ms
            if m["in_reply_to"]
            and "SENT" in m["labels"]
            and not {"DRAFT", "SPAM", "TRASH"}.intersection(m["labels"])
        ),
        default=None,
    )
    if old and reply_at:
        c.execute(
            d.convos.update()
            .where(d.convos.c.id == cid, d.convos.c.reply_later_since < reply_at)
            .values(reply_later_since=None)
        )
    summary = summarize_thread(ms, account["aliases"])
    if snoozed is not None:
        summary["snoozed"] = snoozed
    if summary["in_inbox"]:
        summary["snoozed"] = False
    now = d.now()
    sleeping = summary.get("snoozed", old.snoozed if old else False)
    if summary["in_inbox"] or sleeping:
        summary.update(search_cached_at=None, workspace_until=None)
    elif old and (old.in_inbox or old.snoozed):
        summary.update(search_cached_at=None, workspace_until=now + WINDOW)
    elif (summary["last_sent_at"] or 0) >= now - WINDOW:
        summary.update(
            search_cached_at=None,
            workspace_until=max(
                (old.workspace_until if old else None) or 0, summary["last_sent_at"] + WINDOW
            ),
        )
    elif search_hit and (not old or old.search_cached_at):
        summary["search_cached_at"] = now
    elif not old:
        summary["workspace_until"] = now + WINDOW
    if summary["has_attachments"] is None and old and old.history_id == history:
        summary["has_attachments"] = old.has_attachments
    calendar_header = any(
        "x-google-calendar-notification" in reader.header_map(msg.get("payload", {}))
        or "text/calendar" in reader.header_map(msg.get("payload", {})).get("content-type", "").lower()
        for msg in data["messages"]
    )
    if calendar_header or full:
        summary["calendar_hint"] = calendar_header or any(
            p.get("mimeType") == "text/calendar" or p.get("filename", "").lower().endswith(".ics")
            for msg in data["messages"]
            for p in reader.parts(msg["payload"])
        )
    c.execute(
        t.update()
        .where(t.c.id == key)
        .values(
            **summary,
            original_subject=ms[0]["subject"],
            history_id=history,
            last_synced_at=d.now(),
            unavailable_at=None,
        )
    )
    return cid


def persist(a, batch, projects=None, sleep=None, full=False, search_hit=False):
    results = {}
    with d.engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        for tid, item in batch.items():
            project = None
            if projects:
                candidates = [p for p, matches in projects.items() if tid in matches]
                if len(candidates) == 1:
                    project = candidates[0]
            cid = ingest(
                c, a, tid, item, project, tid in sleep if sleep is not None else None, full, search_hit
            )
            if cid:
                results[tid] = cid
        if full:
            d.evict(c)
    touch()
    return results


def update_hints(c, aid, wanted, files, invites):
    # Only fill unknown MIME state. Opening a thread gives more accurate information.
    t, m = d.threads.c, d.messages.c
    incomplete = select(m.thread_id).where(~m.gone, m.attachments == "null")
    where = (t.account_id == aid) & t.external_id.in_(wanted)
    c.execute(
        d.threads.update()
        .where(where, t.id.in_(incomplete))
        .values(
            has_attachments=t.external_id.in_(files | invites),
            calendar_hint=t.calendar_hint.is_(True) | t.external_id.in_(invites),
        )
    )


def classify(c, aid, wanted, matches, reevaluate):
    # A project query edit may change automatic assignments. Leave organized work alone.
    t, a = d.threads.c, d.convos.c
    query = (
        select(t.external_id, a.id, a.project_id)
        .join(d.convos)
        .where(t.account_id == aid, t.external_id.in_(wanted), ~a.project_manually_assigned)
    )
    query = query.where(
        (a.project_id.is_(None) | ~d.organized()) if reevaluate else a.project_id.is_(None)
    )
    updates = {}
    for tid, cid, prior in c.execute(query).all():
        candidates = [key for key, ids in matches.items() if tid in ids]
        chosen = candidates[0] if len(candidates) == 1 else None
        if chosen != prior:
            c.execute(d.convos.update().where(a.id == cid).values(project_id=chosen))
            updates[cid] = chosen
    return updates


def project_queries(c):
    return {p["id"]: p["gmail_query"] for p in d.rows(c, d.projects) if p["gmail_query"]}


def classify_search(aid, ids):
    # Scope rules to the actual page, including replies that didn't match the search text.
    t, a, m = d.threads.c, d.convos.c, d.messages.c
    with d.engine.connect() as c:
        queries = project_queries(c)
        rows = c.execute(
            select(t.external_id, m.rfc_message_id)
            .select_from(d.threads)
            .join(d.convos)
            .join(d.messages, m.thread_id == t.id)
            .where(
                t.account_id == aid,
                a.id.in_(ids),
                a.project_id.is_(None),
                ~a.project_manually_assigned,
                ~m.gone,
                t.search_cached_at.is_not(None) | (t.workspace_until <= d.now()),
            )
        ).all()
    if not rows or not queries:
        return {}

    # Message-ID is sender-controlled. Only interpolate simple IDs into Gmail syntax.
    terms = set()
    skip = set()
    for tid, raw in rows:
        mid = raw.strip().strip("<>")
        if re.fullmatch(r"[a-zA-Z0-9._+%=/~-]{1,256}@[a-zA-Z0-9._-]{1,255}", mid):
            terms.add("rfc822msgid:" + mid)
        else:
            skip.add(tid)
    wanted = {tid for tid, _ in rows} - skip
    if not wanted:
        return {}
    api = auth.service(get_account(aid))
    matches = {key: set() for key in queries}
    # Bound request URLs even for long threads. Combine all batches before deciding ties.
    batch = []
    for term in sorted(terms) + [None]:
        if batch and (term is None or len(" OR ".join(batch)) + len(term) > 2400):
            scope = "(" + " OR ".join(batch) + ")"
            for key, rule in queries.items():
                matches[key].update(find_ids(api, scope + " (" + rule + ")"))
            batch = []
        if term:
            batch.append(term)
    with d.engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        if queries != project_queries(c):
            return {}
        updates = classify(c, aid, wanted, matches, False)
    if updates:
        touch()
    return updates


def sync(aid, force=False):
    info = status.setdefault(aid, {})
    if not locks[aid].acquire(False):
        info["force_next"] = force or info.get("force_next", False)
        info["catchup"] = True
        return
    stage = "authorization"
    try:
        info.update(syncing=True, error=None)
        account = get_account(aid)
        api = auth.service(account)
        cursor = account["history_id"]
        queued = info.pop("force_next", False)
        initial = force or queued or not cursor
        changed = set()
        stage = "history"
        if not initial:
            try:
                changed, cursor = changes(api, cursor)
            except HttpError as exc:
                if exc.status_code != 404:
                    raise
                initial = True
        discovery_key = "discovery:" + aid
        with d.engine.connect() as c:
            queries = project_queries(c)
            last = c.scalar(select(d.settings.c.value).where(d.settings.c.key == discovery_key)) or {}
        edited = queries != last.get("queries", queries)
        daily = d.now() - last.get("at", 0) >= 86400000
        if initial:
            cursor = run(api.users().getProfile(userId="me"))["historyId"]
        if initial or daily:
            stage = "account setup"
            aliases = run(api.users().settings().sendAs().list(userId="me"))["sendAs"]
            account["aliases"] = sorted({account["email"], *(x["sendAsEmail"].lower() for x in aliases)})
            labels = run(api.users().labels().list(userId="me"))["labels"]
            mapping = {v["id"]: v["name"] for v in labels}
            with d.engine.begin() as c:
                c.execute(
                    insert(d.settings)
                    .values(key="labels:" + aid, value=mapping)
                    .on_conflict_do_update(index_elements=["key"], set_={"value": mapping})
                )
                c.execute(
                    d.accounts.update().where(d.accounts.c.id == aid).values(aliases=account["aliases"])
                )
        discover = initial or daily or edited or bool(changed)
        if discover:
            stage = "mailbox discovery"
            versions = {}
            inbox = find_ids(api, "in:inbox", versions)
            sent = find_ids(api, "in:sent newer_than:30d", versions)
            try:
                sleep = find_ids(api, "in:snoozed", versions)
            except HttpError as exc:
                if exc.status_code != 400:
                    raise
                sleep = None
            wanted = inbox | sent | (sleep or set())
            t = d.threads.c
            with d.engine.connect() as c:
                known = {
                    row.external_id: row
                    for row in c.execute(
                        select(t.external_id, t.history_id, t.snoozed, t.unavailable_at).where(
                            t.account_id == aid
                        )
                    )
                }
                tracked = (
                    set(
                        c.scalars(
                            select(t.external_id)
                            .join(d.convos)
                            .where(t.account_id == aid, d.in_workspace())
                        )
                    )
                    if initial
                    else set()
                )
            fetch = changed.intersection(known.keys() | wanted)
            if initial:
                fetch.update(tracked - wanted)
            for tid in wanted:
                row = known.get(tid)
                if (
                    not row
                    or row.unavailable_at
                    or row.history_id != versions.get(tid)
                    or (sleep is not None and bool(row.snoozed) != (tid in sleep))
                ):
                    fetch.add(tid)
            if sleep is not None:
                fetch.update(tid for tid, row in known.items() if row.snoozed and tid not in sleep)
            stage = "project matching"
            matches = {key: find_ids(api, BASE + " (" + q + ")") for key, q in queries.items()}
            stage = "attachment discovery"
            files = find_ids(api, BASE + " has:attachment")
            invites = find_ids(api, BASE + " filename:ics")
            stage = "thread metadata"
            for ids in (fetch & inbox, fetch - inbox):
                for batch in batches(api, ids, sync_account=aid):
                    persist(account, batch, matches, sleep)
            if initial:
                # Leave changes during discovery for the next incremental pass.
                # Never advance beyond the snapshot we have actually reconciled.
                info["catchup"] = True
        vals = {"history_id": cursor, "last_sync_at": d.now(), "aliases": account["aliases"]}
        if initial:
            vals["last_full_sync_at"] = d.now()
        with d.engine.begin() as c:
            if discover:
                c.exec_driver_sql("BEGIN IMMEDIATE")
                classify(c, aid, wanted, matches, edited)
                update_hints(c, aid, wanted, files, invites)
                value = {"at": d.now() if initial or daily else last.get("at", 0), "queries": queries}
                c.execute(
                    insert(d.settings)
                    .values(key=discovery_key, value=value)
                    .on_conflict_do_update(index_elements=["key"], set_={"value": value})
                )
            c.execute(d.accounts.update().where(d.accounts.c.id == aid).values(**vals))
        info.update(failures=0, retry=0)
        if discover:
            touch()
    except Exception as exc:
        failures = info.get("failures", 0) + 1
        error = failure(exc, stage)
        info.update(
            error=error,
            failures=failures,
            retry=d.now() + min(900, 60 * 2 ** min(failures - 1, 4)) * 1000,
        )
        log.warning("Account sync failed: %s", error)
    finally:
        info["syncing"] = False
        locks[aid].release()


def maintain():
    d.backup()
    with d.engine.begin() as c:
        d.expire_search(c, d.now() - WINDOW)
    touch()


async def poll():
    next_backup = d.now() + 86400000
    workers = {}
    prefetchers = {}
    prefetched = {}
    try:
        while True:
            with d.engine.connect() as c:
                accounts = list(c.execute(select(d.accounts.c.id, d.accounts.c.last_sync_at)))
            for aid, last in accounts:
                if aid in workers and not workers[aid].done():
                    continue
                info = status.setdefault(aid, {})
                if info.get("syncing") or info.get("retry", 0) > d.now():
                    continue
                if info.pop("catchup", False) or d.now() - (last or 0) >= 60000:
                    workers[aid] = asyncio.create_task(asyncio.to_thread(sync, aid))
                elif (
                    last
                    and last != prefetched.get(aid)
                    and (aid not in prefetchers or prefetchers[aid].done())
                ):
                    previous = prefetched.get(aid, last)
                    prefetched[aid] = last
                    prefetchers[aid] = asyncio.create_task(asyncio.to_thread(prefetch, aid, previous))
            if d.now() >= next_backup:
                try:
                    await asyncio.to_thread(maintain)
                except Exception as exc:
                    log.warning("Local maintenance failed: %s", type(exc).__name__)
                next_backup = d.now() + 86400000
            await asyncio.sleep(5)
    finally:
        for task in (*workers.values(), *prefetchers.values()):
            task.cancel()


def search(aid, q, page):
    account = get_account(aid)
    api = auth.service(account)
    data = list_page(api, q, page or None, 20)
    versions = {r["id"]: r.get("historyId") for r in data.get("threads", [])}
    ids = list(versions)
    t = d.threads.c
    with d.engine.begin() as c:
        where = (t.account_id == aid) & t.external_id.in_(ids)
        known = {
            r.external_id: r.conversation_id
            for r in c.execute(select(d.threads).where(where))
            if not r.unavailable_at and r.history_id == versions[r.external_id]
        }
        c.execute(
            d.threads.update()
            .where(where, t.search_cached_at.is_not(None))
            .values(search_cached_at=d.now())
        )
    for batch in batches(api, set(ids) - known.keys()):
        known.update(persist(account, batch, search_hit=True))
    return [known[i] for i in ids if i in known], data.get("nextPageToken")


# Keep only inline part descriptors, never whole Gmail payloads. A batch of
# concurrent image requests for the same message shares one MIME lookup.
_inline_parts = OrderedDict()
_inline_lock = Lock()
_image_locks = [Lock() for _ in range(64)]


def remember_inline(mid, payload):
    parts = {}
    for part in reader.parts(payload):
        mime = part.get("mimeType", "").lower()
        if mime not in {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"}:
            continue
        cid = reader.header_map(part).get("content-id")
        body = part.get("body", {})
        if cid and body.get("size", 0) <= 10_000_000:
            parts[reader.inline_key(cid)] = (mime, body)
    if parts and sum(len(body.get("data", "")) for _, body in parts.values()) <= 512_000:
        with _inline_lock:
            _inline_parts[mid] = parts
            _inline_parts.move_to_end(mid)
            if len(_inline_parts) > 32:
                _inline_parts.popitem(last=False)
    return parts


def inline_image(msg, key):
    mid, external = msg["id"], msg["external_id"]
    api = None
    with _image_locks[hash(mid) % len(_image_locks)]:
        with _inline_lock:
            parts = _inline_parts.get(mid)
        if parts is None:
            api = auth.service(get_account(msg["account_id"])).users().messages()
            root = run(api.get(userId="me", id=external, format="full"))["payload"]
            parts = remember_inline(mid, root)
    if key not in parts:
        return None
    mime, body = parts[key]
    if body.get("attachmentId"):
        if api is None:
            api = auth.service(get_account(msg["account_id"])).users().messages()
        body = run(api.attachments().get(userId="me", messageId=external, id=body["attachmentId"]))
    return reader.decode(body["data"]), mime


def load_invitations(api, data):
    # Gmail can return a separate attachment ID even for an invitation.
    for msg in data.get("messages", []):
        for part in reader.parts(msg.get("payload", {})):
            body = part.get("body", {})
            if not body.get("attachmentId") or body.get("size", 0) > 500_000:
                continue
            if part.get("mimeType") != "text/calendar" and not part.get("filename", "").lower().endswith(
                ".ics"
            ):
                continue
            try:
                body["data"] = run(
                    api.users()
                    .messages()
                    .attachments()
                    .get(userId="me", messageId=msg["id"], id=body["attachmentId"])
                )["data"]
            except HttpError:
                continue


def missing_bodies(thread_id):
    m = d.messages.c
    labels = func.json_each(m.labels).table_valued("value")
    hidden = select(labels.c.value).where(labels.c.value.in_(["TRASH", "SPAM", "DRAFT"])).exists()
    return select(m.id, m.external_id).where(
        m.thread_id == thread_id, ~m.gone, ~hidden, m.id.not_in(select(d.content.c.message_id))
    )


def prefetch(aid, previous_sync):
    # Independent of metadata sync. Keep search-only hits lazy and stop
    # backfilling historical mail near capacity to avoid eviction loops.
    try:
        t = d.threads
        with d.engine.connect() as c:
            candidates = select(t).where(
                t.c.account_id == aid,
                t.c.in_inbox,
                t.c.unavailable_at.is_(None),
                missing_bodies(t.c.id).exists(),
            )
            used = c.scalar(select(func.sum(d.content_size()))) or 0
            if used >= d.BODY_LIMIT * 0.9:
                candidates = candidates.where(t.c.last_message_at >= previous_sync)
            threads = (
                c.execute(candidates.order_by(t.c.last_message_at.desc()).limit(10)).mappings().all()
            )
        for thread in threads:
            if status.get(aid, {}).get("syncing"):
                break
            try:
                fetch_body(thread, background=True)
            except (ValueError, KeyError, TypeError) as exc:
                # A malformed message must not block older conversations.
                log.warning("Skipping invalid message during prefetch (%s)", type(exc).__name__)
    except Exception as exc:
        # Prefetch is optional. A failed pass must never fail mailbox sync.
        log.warning("Inbox prefetch paused (%s)", type(exc).__name__)


_body_locks = [Lock() for _ in range(128)]


def fetch_body(t, background=False):
    # Recheck after waiting for an overlapping reader or background fetch.
    with _body_locks[hash(t["id"]) % len(_body_locks)]:
        with d.engine.connect() as c:
            if background and not c.scalar(
                select(d.threads.c.in_inbox).where(d.threads.c.id == t["id"])
            ):
                return
            missing = c.execute(missing_bodies(t["id"])).all()
        if missing:
            _download(t, missing)


def _download(t, missing):
    a = get_account(t["account_id"])
    api = auth.service(a)
    # A single message costs half a full thread. Two cost the same.
    if len(missing) == 1:
        mid, external = missing[0]
        try:
            msg = run(api.users().messages().get(userId="me", id=external, format="full"))
        except HttpError as exc:
            if exc.status_code != 404:
                raise
        else:
            load_invitations(api, {"messages": [msg]})
            remember_inline(mid, msg["payload"])
            body = reader.bodies(msg["payload"])
            files = reader.metadata(msg, body["html"])["attachments"] or []
            calendar = any(
                p.get("mimeType") == "text/calendar" or p.get("filename", "").lower().endswith(".ics")
                for p in reader.parts(msg["payload"])
            )
            with d.engine.begin() as c:
                store_content(c, mid, body)
                m = d.messages.c
                c.execute(d.messages.update().where(m.id == mid).values(attachments=files))
                remaining = list(c.scalars(select(m.attachments).where(m.thread_id == t["id"], ~m.gone)))
                if all(x is not None for x in remaining):
                    c.execute(
                        d.threads.update()
                        .where(d.threads.c.id == t["id"])
                        .values(
                            has_attachments=any(remaining),
                            calendar_hint=calendar
                            or bool(t["calendar_hint"])
                            or any(
                                f["name"].lower().endswith(".ics") for group in remaining for f in group
                            ),
                        )
                    )
                d.evict(c)
            touch()
            return
    try:
        data = run(api.users().threads().get(userId="me", id=t["external_id"], format="full"))
    except HttpError as exc:
        if exc.status_code != 404:
            raise
        data = None
    if data:
        load_invitations(api, data)
    persist(a, {t["external_id"]: data}, full=True)
