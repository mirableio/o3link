"""View queries. Only the reader touches message bodies."""

from collections import Counter, defaultdict
from functools import lru_cache
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import func, select

from . import db as d
from . import gmail, icons, reader


def get(c, table, key):
    row = c.execute(select(table).where(table.c.id == key)).mappings().first()
    if not row:
        raise HTTPException(404, "Item not found")
    return dict(row)


def common(c):
    prefs = dict(c.execute(select(d.settings.c.key, d.settings.c.value)).tuples().all())
    return {
        "mail_labels": {
            aid: {
                "names": prefs.get("labels:" + aid, {}),
                "visibility": prefs.get("label_visibility:" + aid, {}),
            }
            for aid in c.scalars(select(d.accounts.c.id))
        },
        "projects": sorted(d.rows(c, d.projects), key=lambda x: x["position"]),
        "tracks": sorted(d.rows(c, d.tracks), key=lambda x: x["normalized"]),
        "tasks": d.rows(c, d.tasks),
        "settings": {
            "all_icon": prefs.get("all_icon", "📥"),
            "unsorted_icon": prefs.get("unsorted_icon", "➕"),
            "split": prefs.get("split", False),
            "read_on_open": prefs.get("read_on_open", True),
            "zoom": {k[5:]: v for k, v in prefs.items() if k.startswith("zoom:")},
            "sender_views": {k[5:]: v for k, v in prefs.items() if k.startswith("view:")},
            "images": prefs.get("images", {"mode": "always", "trusted": []}),
        },
    }


def summaries(c, ids=None):
    if ids == []:
        return []
    t, m = d.threads, d.messages
    by_thread = defaultdict(list)
    task_ids = defaultdict(list)
    links = defaultdict(list)

    def scoped(table):
        q = select(table)
        return q if ids is None else q.where(table.c.conversation_id.in_(ids))

    for r in c.execute(scoped(d.refs)):
        task_ids[r.conversation_id].append(r.task_id)
    for link in c.execute(scoped(d.links)).mappings():
        links[link["conversation_id"]].append(dict(link))

    rem = {r["conversation_id"]: dict(r) for r in c.execute(scoped(d.reminders)).mappings()}
    accounts = {
        r["id"]: r
        for r in c.execute(
            select(d.accounts, d.photos.c.id.label("photo_id")).outerjoin(
                d.photos,
                (d.photos.c.account_id == d.accounts.c.id)
                & (d.photos.c.email == func.lower(d.accounts.c.email)),
            )
        ).mappings()
    }
    label_names = {
        r.key: r.value for r in c.execute(select(d.settings).where(d.settings.c.key.like("labels:%")))
    }
    threads = select(t).join(d.convos)
    ms = (
        select(
            m.c.id,
            m.c.thread_id,
            m.c.internal_date,
            m.c.labels,
            m.c.rfc_message_id,
            m.c.sender_email,
            m.c.sender_name,
            m.c.recipients,
            m.c.attachments,
            m.c.gone,
            d.photos.c.id.label("contact_photo"),
            d.stars.c.message_id.label("starred"),
        )
        .outerjoin(
            d.photos, (d.photos.c.account_id == m.c.account_id) & (d.photos.c.email == m.c.sender_email)
        )
        .outerjoin(d.stars, d.stars.c.message_id == m.c.id)
        .order_by(m.c.internal_date, m.c.external_id)
    )
    cv = select(d.convos)
    if ids is not None:
        threads = threads.where(t.c.conversation_id.in_(ids))
        cv = cv.where(d.convos.c.id.in_(ids))
        ms = ms.where(m.c.thread_id.in_(select(t.c.id).where(t.c.conversation_id.in_(ids))))
    for row in c.execute(ms).mappings():
        by_thread[row.thread_id].append(row)
    work = {r.id: dict(r) for r in c.execute(cv).mappings()}
    out = []
    for thread in c.execute(threads).mappings():
        cid = thread.conversation_id
        a = work[cid]
        acc = accounts[thread.account_id]
        aliases = acc["aliases"]
        users = {}
        unread_senders = {}
        last_sender = None
        senders = {}
        own_photo = acc["photo_id"]
        last = False
        replied = False
        waiting = False
        stars = 0
        labels = set()
        google_calendar = False
        kind = "calendar" if thread.calendar_hint else "email"
        last_at = None
        message_ids = []
        for msg in by_thread[thread.id]:
            if msg.id == a["waiting_reference_message_id"]:
                waiting = True
            if msg.starred:
                stars += 1
            if msg.gone or {"DRAFT", "SPAM", "TRASH"}.intersection(msg.labels):
                continue
            message_ids.append(msg.id)
            # Google Calendar sends as the organizer. Other .ics mail can use any provider.
            mid = (msg.rfc_message_id or "").strip("<>").lower()
            if mid.startswith("calendar-") and mid.endswith("@google.com"):
                google_calendar = True
                kind = "calendar"
            mine = gmail.outgoing(msg, aliases)
            if not gmail.self_only(msg, aliases):
                last = mine
            if not mine and waiting and msg.id != a["waiting_reference_message_id"]:
                replied = True
            if mine:
                own_photo = own_photo or msg.contact_photo
            else:
                last_at = msg.internal_date
                senders[msg.sender_email] = msg.contact_photo
            last_sender = "me" if mine else msg.sender_email
            users[last_sender] = "me" if mine else msg.sender_name or msg.sender_email
            if "UNREAD" in msg.labels:
                # Preserve first unread appearance, even if an author replies again.
                unread_senders[last_sender] = None
            labels.update(msg.labels)
            if kind != "calendar" and msg.sender_email.endswith("@github.com"):
                kind = "github"
            if any(x["name"].lower().endswith(".ics") for x in msg.attachments or []):
                kind = "calendar"
        # Use the mailbox portrait only until another sender joins the conversation.
        if not senders and "me" in users and own_photo:
            senders[acc["email"]] = own_photo
        title = thread.original_subject or "(No subject)"
        if not thread.message_count and not thread.unavailable_at:
            continue
        out.append(
            dict(
                **a,
                account_id=acc["id"],
                history_id=thread.history_id,
                message_ids=message_ids,
                original_subject=title,
                title=a["personal_title"] or title,
                task_ids=task_ids[cid],
                links=links[cid],
                reminder=rem.get(cid),
                participants=list(users.values()),
                sender_addresses=list(users),
                unread_senders=list(unread_senders),
                last_sender=last_sender,
                sender_icon=icons.for_thread(senders, google_calendar),
                sent_last=last,
                response_received=replied,
                starred_count=stars,
                label_ids=sorted(labels),
                labels=sorted(label_names.get("labels:" + acc["id"], {}).get(k, k) for k in labels),
                kind=kind,
                google_calendar=google_calendar,
                last_received_at=last_at,
                gmail_url="https://mail.google.com/mail/u/?authuser="
                + quote(acc["email"])
                + "#all/"
                + thread.external_id,
                **{
                    key: thread[key]
                    for key in (
                        "in_inbox",
                        "snoozed",
                        "message_count",
                        "unread_count",
                        "last_message_at",
                        "last_sent_at",
                        "has_attachments",
                        "unavailable_at",
                    )
                },
            )
        )
    return out


def count_tabs(tabs, row, view):
    states = {
        "Inbox": row["in_inbox"],
        "Reply later": row["reply_later_since"],
        "Waiting": row["waiting_since"],
        "Reminders": row["reminder"],
        "Snoozed": row["snoozed"],
        "All mail": True,
    }
    tabs.update(k for k, v in states.items() if v)
    return states.get(view)


def listing(c, params, limit=50, offset=0):
    workspace = common(c)
    t, a = d.threads.c, d.convos.c
    sidebar = Counter()
    unread_projects = Counter()
    unread_tracks = Counter()
    unread = func.count(a.id.distinct()).filter(t.unread_count > 0, t.snoozed.is_not(True))
    for pid, tid, count, pending in c.execute(
        select(a.project_id, a.track_id, func.count(), unread)
        .select_from(d.threads)
        .join(d.convos)
        .where(t.in_inbox)
        .group_by(a.project_id, a.track_id)
    ):
        sidebar[pid or "unsorted"] += count
        if pid and pending:
            unread_projects[pid] += pending
            if tid:
                unread_tracks[tid] += pending
    workspace["unread_projects"] = {key: {"total": n} for key, n in unread_projects.items()}
    workspace["unread_tracks"] = unread_tracks
    sidebar["all"] = sum(sidebar.values())
    project, track, task, view, q = (
        params.get(x, "") for x in ("project", "track", "task", "view", "q")
    )
    # Direct conversations supply a project ID. List URLs supply a slug.
    selected = next((p for p in workspace["projects"] if project in (p["id"], p["slug"])), None)
    if selected:
        project = selected["id"]
    if track:
        slug = selected["slug"] + "-" + track if selected else track
        track = next((t["id"] for t in workspace["tracks"] if t["slug"] == slug), track)
    workspace["filter_ids"] = {"project": project, "track": track}
    view = view or ("All mail" if q else "Inbox")
    flags = set(filter(None, params.get("flags", "").split(",")))
    level = params.get("priority", "")
    # Resolve the scope and counts before loading participants or message labels.
    scope = (
        select(
            a.id,
            a.slug,
            t.in_inbox,
            t.snoozed,
            a.reply_later_since,
            a.waiting_since,
            a.id.in_(select(d.reminders.c.conversation_id)).label("reminder"),
        )
        .select_from(d.threads)
        .join(d.convos)
        .where(d.in_workspace(), (t.message_count > 0) | t.unavailable_at.is_not(None))
    )
    # Include outside matches for the search scope switcher, keeping tabs scoped.
    expand = q and (project or track) and view == "All mail" and not (flags or task or level)
    if project and not expand:
        scope = scope.where(a.project_id.is_(None) if project == "unsorted" else a.project_id == project)
    if track and not expand:
        scope = scope.where(a.track_id == track)
    if task:
        scope = scope.where(a.id.in_(select(d.refs.c.conversation_id).where(d.refs.c.task_id == task)))
    if level:
        scope = scope.where(
            func.coalesce(a.priority, 0) == (int(level) if level in ("0", "1", "2", "3") else -1)
        )
    conditions = {
        "Unread": t.unread_count > 0,
        "With files": t.has_attachments,
        "With notes": a.notes != "",
        "With links": a.id.in_(select(d.links.c.conversation_id)),
        "Without tasks": a.id.not_in(select(d.refs.c.conversation_id)),
        "Starred messages": t.id.in_(select(d.messages.c.thread_id).join(d.stars)),
        "Recently sent": t.last_sent_at >= d.now() - gmail.WINDOW,
    }
    for flag in flags & conditions.keys():
        scope = scope.where(conditions[flag])
    reverse = params.get("sort") == "reverse"
    tabs = Counter()
    # Gmail results are merged and classified client-side across all scopes.
    merged = q and view == "All mail" and not (flags or task or level)

    def page(rows):
        start = offset
        end = start + limit
        if merged:
            return rows
        # If sync moved the boundary, replace the prefix instead of skipping or repeating rows.
        if start and (start > len(rows) or rows[start - 1]["slug"] != params.get("after")):
            start = 0
        if not start and (slug := params.get("through")):
            for i, row in enumerate(rows):
                if row["slug"] == slug:
                    end = max(end, (i // 50 + 1) * 50)
                    break
        workspace["offset"] = start
        return rows[start:end]

    if view == "Reminders":
        due = d.reminders.c.due_at
        scope = scope.outerjoin(d.reminders, d.reminders.c.conversation_id == a.id).order_by(
            due.desc() if reverse else due, a.id
        )
    else:
        date = t.last_sent_at if "Recently sent" in flags else t.last_message_at
        scope = scope.order_by(
            func.coalesce(a.priority, 0).desc(), date if reverse else date.desc(), a.id
        )

    def ordered_summaries(ids):
        by_id = {r["id"]: r for r in summaries(c, ids)}
        return [by_id[i] for i in ids if i in by_id]

    # Most views need only lightweight metadata for counting and sorting.
    if not q and not flags.intersection({"Archived", "I sent last"}):
        matches = [row for row in c.execute(scope).mappings() if count_tabs(tabs, row, view)]
        items = ordered_summaries([row.id for row in page(matches)])
        return dict(**workspace, sidebar=sidebar, tabs=tabs, items=items, outside=[])

    all_rows = ordered_summaries(list(c.scalars(scope)))
    names = {r["id"]: r["name"] for r in workspace["projects"] + workspace["tracks"]}
    names.update({r["id"]: r["title"] + " " + r["external_id"] for r in workspace["tasks"]})
    results = []
    outside = []
    for r in all_rows:
        if (
            q
            and q.casefold()
            not in " ".join(
                [
                    r["title"],
                    r["original_subject"],
                    r["notes"],
                    *r["participants"],
                    *r["sender_addresses"],
                    *r["labels"],
                    *(names.get(k, "") for k in [r["project_id"], r["track_id"], *r["task_ids"]]),
                    *(link["title"] + " " + link["url"] for link in r["links"]),
                ]
            ).casefold()
        ):
            continue
        if expand and (
            (project and (r["project_id"] or "unsorted") != project)
            or (track and r["track_id"] != track)
        ):
            outside.append(r)
            continue
        if "Archived" in flags and (r["in_inbox"] or r["snoozed"] or not r["last_received_at"]):
            continue
        if "I sent last" in flags and not r["sent_last"]:
            continue
        if count_tabs(tabs, r, view):
            results.append(r)

    results = page(results)
    return dict(**workspace, sidebar=sidebar, tabs=tabs, items=results, outside=outside)


# Cache only immutable body presentation. Labels, people, files and stars are
# assembled afresh on every read. Keep unusually large messages out of RAM.
@lru_cache(maxsize=128)
def _presentation(mid, fetched_at, sender, subject, in_reply_to, html, plain_text, first):
    return reader.present(
        dict(
            id=mid,
            sender_email=sender,
            subject=subject,
            in_reply_to=in_reply_to,
            html=html,
            plain_text=plain_text,
            event=None,
        ),
        include_quote_html=first,
    )


def presentation(msg, first):
    if msg.event or len(msg.html) + len(msg.plain_text) > 350_000:
        return reader.present(msg, include_quote_html=first)
    return _presentation(
        msg.id,
        msg.fetched_at,
        msg.sender_email,
        msg.subject,
        msg.in_reply_to,
        msg.html,
        msg.plain_text,
        first,
    )


def detail(slug, cached_only=False):
    t, m = d.threads, d.messages
    with d.engine.connect() as c:
        thread = (
            c.execute(select(t).join(d.convos).where(d.convos.c.slug == slug.lower())).mappings().first()
        )
        if not thread:
            raise HTTPException(404, "Conversation not found")
        cid = thread.conversation_id
        missing = c.scalar(select(gmail.missing_bodies(thread.id).exists()))
    pending = bool(missing and cached_only and not thread.unavailable_at)
    warning = ""
    if missing and not pending and not thread.unavailable_at:
        try:
            gmail.fetch_body(thread)
        except Exception:
            warning = "Some content is unavailable. Check the connection or reconnect Gmail."
    with d.engine.begin() as c:
        rows = summaries(c, [cid])
        if not rows:
            raise HTTPException(404, "Conversation unavailable")
        account = get(c, d.accounts, thread.account_id)
        stars = set(c.scalars(select(d.stars.c.message_id)))
        messages = []
        own_addresses = {account["email"].lower(), *account["aliases"]}
        participants = own_addresses.copy()
        complete = True
        for msg in c.execute(
            select(
                m,
                d.content.c.fetched_at,
                d.content.c.plain_text,
                d.content.c.html,
                d.content.c.event,
                d.photos.c.id.label("photo_id"),
            )
            .outerjoin(d.content)
            .outerjoin(
                d.photos,
                (d.photos.c.account_id == m.c.account_id) & (d.photos.c.email == m.c.sender_email),
            )
            .where(m.c.thread_id == thread.id)
            .order_by(m.c.internal_date, m.c.external_id)
        ).mappings():
            if msg.gone or {"DRAFT", "SPAM", "TRASH"}.intersection(msg.labels):
                continue
            if msg.plain_text is None:
                complete = False
            data = (
                presentation(msg, first=not messages)
                if msg.plain_text is not None
                else {
                    "body": "Loading message…" if pending else "Message unavailable",
                    "html": "",
                    "event": None,
                    "signature": "",
                    "quote": "",
                }
            )
            # First appearance in visible headers, regardless of To/Cc changes.
            participants.add(msg.sender_email)
            added = []
            for field in ("to", "cc"):
                for person in msg.recipients.get(field, []):
                    address = person["email"]
                    if address and address not in participants:
                        participants.add(address)
                        if messages:
                            added.append(person)
            messages.append(
                dict(
                    id=msg.id,
                    added_recipients=added,
                    slug=msg.slug,
                    name=msg.sender_name or msg.sender_email,
                    email=msg.sender_email,
                    photo_id=msg.photo_id,
                    subject=msg.subject,
                    recipients={
                        field: [dict(person, mine=person["email"] in own_addresses) for person in people]
                        for field, people in msg.recipients.items()
                    },
                    at=msg.internal_date,
                    mine=gmail.outgoing(msg, account["aliases"]),
                    unread="UNREAD" in msg.labels,
                    starred=msg.id in stars,
                    labels=msg.labels,
                    files=msg.attachments or [],
                    **data,
                )
            )
        c.execute(t.update().where(t.c.id == thread.id).values(last_accessed_at=d.now()))
        c.execute(
            d.content.update()
            .where(d.content.c.message_id.in_([v["id"] for v in messages]))
            .values(last_accessed_at=d.now())
        )
    return {
        "row": rows[0],
        "messages": messages,
        "warning": warning,
        "pending": pending,
        "complete": complete,
    }
