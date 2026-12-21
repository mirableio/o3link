"""WhatsApp reader. Chat organization belongs to this workspace, messages to wacli."""

import re
import subprocess
import time
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from . import db as d
from . import o3chat
from . import wacli as wa
from .media_versions import mark_versions
from .slugs import mail_slug

router = APIRouter(prefix="/api/whatsapp")
chat_param = Query(
    pattern=r"^([0-9][0-9.-]*@(g\.us|s\.whatsapp\.net|lid|newsletter|bot)|[0-9]+@broadcast)$",
    max_length=100,
)
Chat = Annotated[str, chat_param]
Mid = Annotated[str, Query(min_length=1, max_length=250, pattern=r"^[^\x00-\x1f]+$")]
chats, stars = d.wa_chats, d.wa_stars


@lru_cache(maxsize=2)
def directory(store):
    return wa.Directory()


@router.get("/desktop")
def desktop_status():
    return dict(installed=o3chat.APP.is_dir(), enabled=o3chat.enabled())


@router.post("/desktop")
def configure_desktop(enabled: bool):
    if enabled and not o3chat.request("identities", check=True):
        raise HTTPException(
            503,
            "o3chat couldn't read WhatsApp Desktop. Check that Desktop is set up and allow o3chat in System Settings → Privacy & Security → Files & Folders, then retry.",
        )
    o3chat.configure(enabled)
    directory.cache_clear()
    return desktop_status()


def verify(store):
    if wa.store() != store:
        raise HTTPException(409, "WhatsApp archive changed. Reload the page.")


def hidden(m):
    return m.get("Revoked") or m.get("DeletedForMe")


def read_eligible(m):
    # wacli rejects reactions and empty placeholders as --through-message-id.
    return not (
        m["FromMe"]
        or hidden(m)
        or m.get("ReactionToID")
        or m.get("ReactionEmoji")
        or (m.get("DisplayText") == "(message)" and not (m.get("Text") or "").strip())
        or (m["ChatJID"].endswith("@g.us") and m.get("SenderJID") == m["ChatJID"])
    )


def kind(m):
    if hidden(m) or not m.get("MediaType"):
        return ""
    mime = (m.get("MimeType") or "").split(";")[0].lower()
    if mime in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        return "image"
    if mime in ("audio/ogg", "audio/mpeg", "audio/mp4", "audio/aac", "audio/wav"):
        return "audio"
    if mime == "application/pdf":
        return "pdf"
    if mime in ("video/mp4", "video/webm"):
        return "video"
    return "file"


def mention_ids(rows):
    return {jid for row in rows for jid in row.get("mentioned_jids") or []}


def mention_parts(book, row, text):
    """Alternate literal text and confirmed mentions, preserving whitespace and punctuation."""
    ids = row.get("mentioned_jids")
    if not ids or not text or "@" not in text:
        return None
    labels = {}
    for jid in ids:
        if not re.fullmatch(r"[0-9]+@(?:lid|s\.whatsapp\.net)", jid):
            continue
        name = book.name(jid)
        if name == "Unknown contact":
            continue
        labels[jid.split("@")[0]] = name
        if alias := book.aliases.get(jid):
            labels[alias.split("@")[0]] = name

    parts = []
    start = 0
    for match in re.finditer(r"(?<![\w@])@([0-9]+)(?![\w@])", text):
        if name := labels.get(match[1]):
            parts.extend((text[start : match.start()], "@" + name))
            start = match.end()
    return [*parts, text[start:]] if parts else None


def business_buttons(m):
    buttons = []
    for button in m.get("Buttons") or []:
        label = (button.get("display_text") or "").strip()
        if not label:
            continue
        url = button.get("url") if button.get("type") == "url" else None
        if url:
            try:
                parsed = urlsplit(url)
                if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username:
                    url = None
            except ValueError:
                url = None
        buttons.append(dict(label=label, url=url or None))
    return buttons


def link_previews(book, chat, rows):
    if not chat:
        return {}
    ids = [
        m["MsgID"] for m in rows if not hidden(m) and re.search(r"https?://", m.get("Text") or "", re.I)
    ]
    if not ids:
        return {}
    book.resolve({chat})
    chats = [chat, book.aliases.get(chat) or chat]
    return o3chat.request("previews", {"chats": chats, "ids": ids}) or {}


def normalize(store, rows, chat=None):
    book = directory(store)
    rows = [
        m
        for m in rows
        if not m.get("DeletedForMe")
        and not (
            m.get("DisplayText") == "(message)"
            and not m.get("Text")
            and not kind(m)
            and not m.get("Buttons")
        )
    ]
    book.resolve(
        {m.get(k) for k in ("SenderJID", "quoted_sender_jid") for m in rows} | mention_ids(rows)
    )
    available = (
        (book.attachments(chat, [m["MsgID"] for m in rows if kind(m) and not m.get("LocalPath")]) or [])
        if chat
        else []
    )
    previews = link_previews(book, chat, rows)
    roster = book.roster(chat) if rows else {}
    result = []
    for m in rows:
        jid = m.get("SenderJID") or ""
        mid = m["MsgID"]
        media = kind(m)
        body = m.get("Text") or m.get("MediaCaption") or ("" if media else m.get("DisplayText"))
        if media == "audio" and body == "[Audio]":
            body = m.get("MediaCaption") or ""
        body = "Message deleted" if hidden(m) else body or ""
        parts = mention_parts(book, m, body)
        target = m.get("ReactionToID") or ""
        sender = "You" if m["FromMe"] else book.name(jid, m.get("SenderName"))
        quoted = m.get("quoted_sender_jid") or ""
        quoted_by = book.name(quoted, m.get("quoted_sender_name")) if quoted else ""
        result.append(
            dict(
                id=mid,
                reaction_to=target,
                emoji="" if hidden(m) else m.get("ReactionEmoji") or "",
                reactor=("self" if m["FromMe"] else jid) if target else "",
                chat=m["ChatJID"],
                at=m["Timestamp"],
                mine=m["FromMe"],
                edited=bool(m.get("Edited")) and not hidden(m),
                sticker=media == "image" and m.get("MediaType") == "sticker",
                buttons=[] if hidden(m) else business_buttons(m),
                forwarded=bool(m.get("IsForwarded")) and not hidden(m),
                sender=sender,
                sender_profile=book.profile_name(jid)
                if not m["FromMe"] and m["ChatJID"].endswith("@g.us")
                else "",
                sender_label=roster.get(jid) or roster.get(book.aliases.get(jid, ""), ""),
                sender_phone="" if m["FromMe"] else book.member_phone(roster, jid, sender),
                text="".join(parts) if parts else body,
                mention_parts=parts,
                link_preview=previews.get(mid) if not hidden(m) else None,
                quote="" if hidden(m) else m.get("quoted_text") or "",
                quote_id=m.get("quoted_msg_id") or "",
                quoted_by=quoted_by,
                quoted_profile=book.profile_name(quoted) if quoted else "",
                quoted_phone=book.member_phone(roster, quoted, quoted_by),
                kind=media,
                filename=(m.get("Filename") or "") if media else "",
                available=bool(media and (mid in available or m.get("LocalPath"))),
                eligible=read_eligible(m),
            )
        )
    if chat:
        mark_versions(rows, result, cached_file)
    return result


@router.get("/avatar/{key}")
def avatar(store: str, key: str):
    # Serve only images already loaded by the chat list. No subprocess per row.
    photo = directory(store).photos.get(key)
    if not photo:
        raise HTTPException(404, "Profile picture unavailable")
    return Response(photo, media_type="image/jpeg")


def local_chats(c, store, jids):
    # Only write when the archive has new chats. A concurrent request can
    # claim the same chat or slug, so re-read and retry only missing rows.
    query = select(chats).where(chats.c.store == store)
    local = {x.jid: x for x in c.execute(query)}
    while missing := jids - local.keys():
        c.execute(
            insert(chats).on_conflict_do_nothing(),
            [dict(store=store, jid=jid, slug=mail_slug()) for jid in missing],
        )
        local = {x.jid: x for x in c.execute(query)}
    return local


def whatsapp_url(jid, book):
    # Desktop accepts phone numbers but ignores group and private chat IDs.
    address = (book.aliases.get(jid) or jid) if jid.endswith("@lid") else jid
    if match := re.fullmatch(r"([1-9][0-9]{5,14})@s\.whatsapp\.net", address):
        return f"whatsapp://send?phone={match[1]}"
    return None


@router.post("/open")
def open_chat(store: str, chat: Chat):
    verify(store)
    with d.engine.connect() as c:
        if not c.scalar(select(chats.c.slug).where(chats.c.store == store, chats.c.jid == chat)):
            raise HTTPException(404, "Chat unavailable")
    book = directory(store)
    if chat.endswith("@lid"):
        book.resolve({chat})
    url = whatsapp_url(chat, book)
    if not url and not chat.endswith(("@g.us", "@lid")):
        raise HTTPException(422, "Unsupported WhatsApp conversation")
    try:
        command = ["/usr/bin/open", "-b", "net.whatsapp.WhatsApp"]
        if url:
            command.append(url)
        subprocess.run(
            command,
            check=True,
            timeout=5,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Could not launch WhatsApp Desktop on this Mac.") from exc


def chat_changes(since):
    # Each reader owns its checkpoint. On expiry or a large backlog, invalidate
    # the open view once rather than replaying the archive.
    if since:
        try:
            page = wa.call("messages", "changes", "--since", since, "--limit", "500")
        except HTTPException as exc:
            if exc.status_code not in (409, 502):
                raise
        else:
            if not page["has_more"]:
                changed = {}
                for change in page["changes"]:
                    for prefix in ("", "new_"):
                        if jid := change.get(prefix + "chat_jid"):
                            changed.setdefault(jid, []).append(change[prefix + "msg_id"])
                return page["store_id"], page["next_checkpoint"], changed
    page = wa.call("messages", "changes", "--checkpoint")
    return page["store_id"], page["next_checkpoint"], None


def link_broadcasts(items, changes):
    """Desktop files incoming broadcasts in the sender's direct conversation.
    Keep the original wacli keys for media, stars and message lookups.
    """
    candidates = [
        x for x in items if x["jid"].endswith("@broadcast") and not (x["pinned"] or x["archived"])
    ]
    if not candidates or not o3chat.enabled():
        return items
    direct = {x["jid"]: x for x in items if x["jid"].endswith("@s.whatsapp.net")}
    sources = []
    # Bound work on the index refresh. Never fold partial or mixed-sender lists.
    for source in candidates[:5]:
        jid = source["jid"]
        try:
            page = wa.call("messages", "list", "--chat", jid, "--limit", "70")
        except HTTPException:
            continue
        rows = page.get("messages") or []
        if not rows or (page.get("page") or {}).get("has_more"):
            continue
        sender = rows[0].get("SenderJID")
        if sender not in direct or any(
            m["FromMe"] or m["ChatJID"] != jid or m.get("SenderJID") != sender for m in rows
        ):
            continue
        sources.append((source, sender, [m["MsgID"] for m in rows]))
    if not sources:
        return items
    matches = (
        o3chat.request(
            "broadcastSessions",
            dict(
                ids=[mid for _, _, ids in sources for mid in ids],
                chats=[sender for _, sender, ids in sources for _ in ids],
            ),
        )
        or []
    )
    sessions = {(mid, sender): (count, last) for mid, sender, count, last in matches}
    linked = set()
    for source, sender, ids in sources:
        if not all((mid, sender) in sessions for mid in ids):
            continue
        target = direct[sender]
        fields = ("notes", "title", "project_id")
        if any(source[k] for k in fields):
            if any(target[k] for k in fields):
                continue  # Never hide independently organized conversations.
            target.update({k: source[k] for k in fields}, edit_jid=source["jid"])
        linked.add(source["jid"])
        target.setdefault("broadcasts", []).append(dict(jid=source["jid"], slug=source["slug"], ids=ids))
        if changes is not None and source["jid"] in changes:
            changes.setdefault(sender, []).extend(changes[source["jid"]])
        if source["at"] and source["at"] >= (target["at"] or ""):
            target.update(at=source["at"], preview=source["preview"])
        count, last = sessions[ids[0], sender]
        if last in ids and count.isdigit():
            target.update(unread=int(count), desktop_read=True)
    if linked:
        items = [x for x in items if x["jid"] not in linked]
        items.sort(key=lambda x: x["at"] or "", reverse=True)
    return items


@router.get("/chats")
def index(retry_desktop: bool = False, since: Annotated[str, Query(max_length=512)] = ""):
    store, checkpoint, changes = chat_changes(since)
    book = directory(store)
    if retry_desktop and not book.desktop:
        book.until = 0
    rows = wa.call("chats", "list", "--limit", "10000") or []
    recent = wa.call("messages", "list", "--limit", "600").get("messages") or []
    book.resolve({x["jid"] for x in rows if not x["jid"].endswith("@g.us")} | mention_ids(recent))
    previews = {}
    for m in recent:
        if not hidden(m) and m["ChatJID"] not in previews:
            t = m.get("Text") or m.get("MediaCaption") or m.get("MediaType")
            if t:
                if parts := mention_parts(book, m, t):
                    t = "".join(parts)
                previews[m["ChatJID"]] = ("You: " if m["FromMe"] else "") + t[:160]
    with d.engine.begin() as c:
        local = local_chats(c, store, {r["jid"] for r in rows})
        saved = [
            dict(chat=x.jid, id=x.mid)
            for x in c.execute(
                select(stars).where(stars.c.store == store).order_by(stars.c.created_at.desc())
            )
        ]
        projects = [
            dict(id=x.id, name=x.name, category=x.category, slug=x.slug, icon=x.icon)
            for x in c.execute(
                select(d.projects)
                .where(d.projects.c.archived_at.is_(None))
                .order_by(d.projects.c.position)
            )
        ]
        prefs = dict(
            c.execute(
                select(d.settings.c.key, d.settings.c.value).where(
                    d.settings.c.key.in_(["all_icon", "unsorted_icon"])
                )
            )
            .tuples()
            .all()
        )
    active = {p["id"] for p in projects}
    items = []
    now = time.time()
    for r in rows:
        j = r["jid"]
        muted_until = r.get("muted_until") or 0
        x = local[j]
        group = j.endswith(("@g.us", "@newsletter"))
        name = (r.get("name") or "Group") if group else book.name(j, r.get("name"))
        items.append(
            dict(
                jid=j,
                slug=x.slug,
                desktop_mode="direct"
                if whatsapp_url(j, book)
                else "search"
                if j.endswith(("@g.us", "@lid")) and name not in ("Unknown contact", "Group")
                else None,
                name=name,
                profile=book.profile_name(j) if not group else "",
                avatar=book.avatar(j),
                group=group,
                at=r.get("last_message_ts"),
                preview=previews.get(j, ""),
                title=x.title,
                notes=x.notes,
                project_id=x.project_id if x.project_id in active else None,
                pinned=bool(r.get("pinned")),
                muted=muted_until == -1 or muted_until > now,
                archived=bool(r.get("archived")),
                unread=r.get("unread_count") or int(bool(r.get("unread"))),
            )
        )
    return dict(
        store=store,
        checkpoint=checkpoint,
        changes=changes,
        connected=wa.connected(),
        desktop_unavailable=not book.desktop and o3chat.enabled(),
        projects=projects,
        icons=prefs,
        items=link_broadcasts(items, changes),
        stars=saved,
    )


@router.get("/messages")
def messages(
    store: str,
    chat: Annotated[str | None, chat_param] = None,
    q: str = "",
    cursor: str = "",
    around: str = "",
):
    verify(store)
    if around and chat:
        rows = wa.call(
            "messages", "context", "--chat", chat, "--id", around, "--before", "15", "--after", "15"
        )
        return dict(items=normalize(store, rows or [], chat), cursor="")
    if not chat and not q.strip():
        raise HTTPException(422, "Choose a chat or enter a search.")
    args = ["messages", "search"] if q else ["messages", "list"]
    if chat:
        args += ["--chat", chat]
    if cursor:
        args += ["--cursor", cursor]
    args += ["--limit", "70"]
    if q:
        args += ["--", q]
    result = wa.call(*args)
    page = result.get("page") or {}
    return dict(
        items=normalize(store, result.get("messages") or [], chat),
        cursor=page.get("next_cursor") if page.get("has_more") else "",
    )


class Edit(BaseModel):
    project_id: str | None = None
    title: str = Field("", max_length=160)
    notes: str = ""


@router.post("/edit")
def edit(store: str, chat: Chat, edit: Edit):
    verify(store)
    values = edit.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(422, "No changes supplied")
    with d.engine.begin() as c:
        if edit.project_id is not None and not c.scalar(
            select(d.projects.c.id).where(
                d.projects.c.id == edit.project_id, d.projects.c.archived_at.is_(None)
            )
        ):
            raise HTTPException(422, "Choose an active project")
        row = chats.update().where(chats.c.store == store, chats.c.jid == chat)
        if not c.execute(row.values(**values)).rowcount:
            local_chats(c, store, {chat})
            c.execute(row.values(**values))


@router.post("/star")
def star(store: str, chat: Chat, mid: Mid, on: bool):
    verify(store)
    with d.engine.begin() as c:
        if on:
            c.execute(insert(stars).values(store=store, jid=chat, mid=mid).on_conflict_do_nothing())
        else:
            c.execute(
                stars.delete().where(stars.c.store == store, stars.c.jid == chat, stars.c.mid == mid)
            )


@router.get("/starred")
def starred(store: str, offset: int = 0):
    verify(store)
    with d.engine.connect() as c:
        keys = c.execute(
            select(stars)
            .where(stars.c.store == store)
            .order_by(stars.c.created_at.desc())
            .limit(25)
            .offset(offset)
        ).all()
    rows = []
    for x in keys:
        try:
            rows.append(wa.show(x.jid, x.mid))
        except HTTPException:
            continue
    return normalize(store, rows)


@router.post("/archive")
def archive(store: str, chat: Chat, archived: bool):
    verify(store)
    current = wa.call("chats", "show", "--jid", chat)
    if not current or current.get("jid") != chat:
        raise HTTPException(404, "Chat unavailable")
    if current.get("archived") != archived:
        wa.call("chats", "archive" if archived else "unarchive", "--chat", chat, write=True, timeout=20)


@router.post("/read")
def read(store: str, chat: Chat, through: str = ""):
    verify(store)
    if chat.endswith("@broadcast"):
        raise HTTPException(409, "Open the sender in WhatsApp to change broadcast read status.")
    if through:
        m = wa.show(chat, through)
        if not read_eligible(m):
            raise HTTPException(
                422, "Choose an incoming message. Reactions cannot be marked read individually."
            )
        # wacli sends at most 100 receipts per call. Bound the work by the
        # initial unread count and keep the same cutoff even if more arrive.
        current = wa.call("chats", "show", "--jid", chat)
        if not current or current.get("jid") != chat:
            raise HTTPException(404, "Chat unavailable")
        unread = current.get("unread_count") or 1
        for offset in range(0, unread, 100):
            result = wa.call(
                "chats",
                "mark-read",
                "--chat",
                chat,
                "--receipts",
                "--through-message-id",
                through,
                write=True,
                timeout=20,
            )
            sent = result.get("receipts") if isinstance(result, dict) else None
            if not isinstance(sent, int):
                raise HTTPException(
                    502, "WhatsApp did not confirm receipt dispatch. Refresh before retrying."
                )
            if not sent and not offset:
                raise HTTPException(
                    409, "No unread messages found locally through this point. No receipts sent."
                )
            if sent < 100:
                break
    else:
        wa.call("chats", "mark-unread", "--chat", chat, write=True, timeout=20)


def cached_file(m):
    local = m.get("LocalPath")
    if local:
        root = Path.home() / ".wacli"
        file = (root / local).resolve()
        if file.is_relative_to(root / "media") and file.is_file():
            return file
    return None


@router.post("/download")
def download(store: str, chat: Chat, mid: Mid):
    verify(store)
    m = wa.show(chat, mid)
    if not kind(m):
        raise HTTPException(404, "No attachment")
    if not cached_file(m) and not directory(store).attachments(chat, [mid]):
        wa.call(
            "media",
            "download",
            "--chat",
            chat,
            "--id",
            mid,
            "--max-size-mb",
            "50",
            write=True,
            timeout=45,
        )
        if not cached_file(wa.show(chat, mid)):
            raise HTTPException(404, "File not available locally.")


def media_folder():
    # Keep the temporary copy alive until the response finishes streaming.
    with TemporaryDirectory() as folder:
        yield Path(folder)


@router.get("/media")
def media(
    folder: Annotated[Path, Depends(media_folder)],
    store: str,
    chat: Chat,
    mid: Mid,
    view: Literal["inline", "preview", "download"] = "inline",
):
    verify(store)
    m = wa.show(chat, mid)
    typ = kind(m)
    file = cached_file(m)
    if typ and not file:
        file = directory(store).attachments(chat, [mid], folder / "attachment")
    if not typ or not file:
        raise HTTPException(404, "Attachment unavailable")
    if view == "download" or typ == "file":
        return FileResponse(
            file,
            media_type="application/octet-stream",
            filename=Path(m.get("Filename") or file.name).name,
        )
    if typ == "pdf":
        try:
            jpg = subprocess.run(
                [
                    "pdftoppm",
                    "-singlefile",
                    "-scale-to",
                    "550" if view == "preview" else "1600",
                    "-jpeg",
                    str(file),
                ],
                capture_output=True,
                timeout=10,
                check=True,
            ).stdout
        except OSError, subprocess.SubprocessError:
            raise HTTPException(422, "PDF preview unavailable") from None
        return Response(jpg, media_type="image/jpeg")
    return FileResponse(file, media_type=m["MimeType"].split(";")[0])
