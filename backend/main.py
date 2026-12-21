import asyncio
import json
import os
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, gmail, icons, mail_actions, photos, reader
from . import conversations as cv
from . import db as d
from .slugs import unique_slug
from .whatsapp import router as whatsapp_router


def inbox_domains():
    with d.engine.connect() as c:
        ids = list(c.scalars(select(d.threads.c.conversation_id).where(d.threads.c.in_inbox)))
        rows = cv.summaries(c, ids)
        fresh = set(
            c.scalars(select(d.sender_icons.c.domain).where(d.sender_icons.c.refresh_at > d.now()))
        )
    return {
        url.removeprefix("/api/icons/")
        for row in rows
        if not row["priority"] and (url := row["sender_icon"]) and url.startswith("/api/icons/")
    } - fresh


async def warm_icons():
    revision = None
    while True:
        if gmail.revision != revision:
            revision = gmail.revision
            try:
                domains = await asyncio.to_thread(inbox_domains)
                await asyncio.gather(*(icons.image(domain) for domain in domains))
            except Exception:
                icons.log.exception("Inbox icon prefetch failed")
        await asyncio.sleep(10)


@asynccontextmanager
async def life(app):
    os.umask(0o077)
    d.migrate()
    with d.engine.begin() as c:
        d.expire_search(c, d.now() - gmail.WINDOW)
    task = asyncio.create_task(gmail.poll())
    photo_task = asyncio.create_task(photos.poll())
    icon_task = asyncio.create_task(warm_icons())
    try:
        yield
    finally:
        task.cancel()
        photo_task.cancel()
        icon_task.cancel()


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(whatsapp_router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local(req: Request, call_next):
    if (req.method != "GET" or "origin" in req.headers) and req.headers.get("origin") != auth.ORIGIN:
        return Response(status_code=403)
    if req.url.path.startswith("/api/") and req.headers.get("sec-fetch-site") == "cross-site":
        return Response(status_code=403)
    res = await call_next(req)
    res.headers.update(
        {
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "private, max-age=3600"
            if req.url.path.startswith(("/api/inline/", "/api/icons/")) and res.status_code == 200
            else "no-store",
        }
    )
    return res


@app.exception_handler(IntegrityError)
async def conflict(req, exc):
    return JSONResponse({"detail": "Duplicate or invalid reference. Refresh and try again."}, 409)


@app.get("/api/status")
def status():
    with d.engine.connect() as c:
        accounts = [
            dict(
                id=a.id,
                email=a.email,
                photo_id=c.scalar(
                    select(d.photos.c.id).where(
                        d.photos.c.account_id == a.id, d.photos.c.email == a.email.lower()
                    )
                ),
                writable=auth.writable(a._mapping),
                last_sync_at=a.last_sync_at,
                photos_synced_at=a.photos_synced_at,
                photos_syncing=photos.locks[a.id].locked(),
                photos_error=photos.errors.get(a.id),
                photo_count=c.scalar(
                    select(func.count()).select_from(d.photos).where(d.photos.c.account_id == a.id)
                )
                if a.photos_synced_at
                else 0,
                **gmail.status.get(a.id, {}),
            )
            for a in c.execute(select(d.accounts))
        ]
        due, latest = c.execute(
            select(func.count(), func.max(d.reminders.c.due_at)).where(d.reminders.c.due_at <= d.now())
        ).one()
        alerts = c.scalar(select(d.settings.c.value).where(d.settings.c.key == "alerts"))
    project = (
        json.loads(auth.CLIENT.read_text())["installed"].get("project_id", "")
        if auth.CLIENT.exists()
        else ""
    )
    return {
        "configured": auth.CLIENT.exists(),
        "project": project,
        "alerts": bool(alerts),
        "latest_due": latest,
        "accounts": accounts,
        "due": due,
        "revision": gmail.revision,
    }


@app.post("/api/accounts/connect")
def connect(data: dict, upgrade: str = ""):
    if data:
        auth.configure(data)
    return {"url": auth.begin(upgrade)}


@app.get("/oauth/callback")
def callback(background: BackgroundTasks, state: str = "", code: str = ""):
    try:
        aid, contacts = auth.finish(state, code)
    except Exception:
        return RedirectResponse("/settings?failed=1")
    if contacts:
        background.add_task(photos.sync, aid)
        return RedirectResponse("/settings?photos=1")
    background.add_task(gmail.sync, aid)
    gmail.touch()
    return RedirectResponse(
        "/settings?connected=1" if auth.writable(gmail.get_account(aid)) else "/mail"
    )


@app.post("/api/accounts/{aid}/photos/{action}")
def contact_photos(aid: str, action: str, background: BackgroundTasks):
    with d.engine.connect() as c:
        account = cv.get(c, d.accounts, aid)
    if action == "connect":
        return {"url": auth.begin(photos=aid)}
    if action == "disconnect":
        photos.disconnect(aid)
    elif action == "sync" and account["photos_synced_at"] is not None:
        background.add_task(photos.sync, aid)
    else:
        raise HTTPException(400, "Connect contacts first.")


@app.get("/api/icons/{domain}")
async def sender_icon(domain: str):
    data = await icons.image(domain)
    return Response(data, media_type="image/png") if data else Response(status_code=204)


@app.get("/api/photos/{pid}")
def photo(pid: str):
    return photos.image(pid)


@app.post("/api/sync")
def sync(background: BackgroundTasks, recovery: bool = False, account: str = ""):
    with d.engine.connect() as c:
        for aid in c.scalars(select(d.accounts.c.id)):
            if not account or account == aid:
                background.add_task(gmail.sync, aid, recovery)


@app.get("/api/conversations")
def listing(request: Request, limit: int = 50, offset: int = 0):
    with d.engine.connect() as c:
        return cv.listing(c, request.query_params, max(1, limit), max(0, offset))


@app.get("/api/search/gmail")
def search(account: str, q: str, page: str = ""):
    try:
        ids, token = gmail.search(account, q, page)
    except Exception:
        raise HTTPException(502, "Gmail search failed. Check your connection.") from None
    with d.engine.connect() as c:
        rows = {r["id"]: r for r in cv.summaries(c, ids)}
    return {"items": [rows[i] for i in ids if i in rows], "next": token}


@app.post("/api/search/classify")
def classify_search(account: str, ids: list[str]):
    if len(ids) > 20:
        raise HTTPException(422, "Expected one search page")
    try:
        return gmail.classify_search(account, ids)
    except Exception:
        raise HTTPException(502, "Project matching failed") from None


@app.get("/api/mail/{slug}")
def detail(slug: str, cached_only: bool = False):
    return cv.detail(slug, cached_only)


@app.post("/api/conversations/{cid}/gmail")
def modify_gmail(cid: str, command: mail_actions.Command):
    return mail_actions.apply(cid, command)


class Link(BaseModel):
    title: str = ""
    url: str


class Reminder(BaseModel):
    due_at: int
    purpose: str


class Edit(BaseModel, extra="forbid"):
    project_id: str | None = None
    track_id: str | None = None
    priority: int | None = Field(None, ge=0, le=3)
    personal_title: str | None = None
    notes: str = ""
    waiting: bool = False
    reply_later: bool = False
    task_ids: list[str] = []
    links: list[Link] = []
    reminder: Reminder | None = None


def check_url(url):
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
        raise HTTPException(422, "Enter an http or https URL.")


@app.patch("/api/conversations/{cid}")
def edit(cid: str, edit: Edit):
    fields = edit.model_dump(exclude_unset=True)
    with d.engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        old = cv.get(c, d.convos, cid)
        if "project_id" in fields:
            fields["project_manually_assigned"] = True
            if old["project_id"] != fields["project_id"]:
                fields.setdefault("track_id", None)
        if fields.get("track_id") and cv.get(c, d.tracks, fields["track_id"])[
            "project_id"
        ] != fields.get("project_id", old["project_id"]):
            raise HTTPException(422, "Choose a track in this project.")
        if "personal_title" in fields:
            fields["personal_title"] = (edit.personal_title or "").strip() or None
        if "priority" in fields:
            fields["priority"] = edit.priority or None
        for k in ["reply_later", "waiting"]:
            if k not in fields:
                continue
            active = fields.pop(k)
            fields[k + "_since"] = (old[k + "_since"] or d.now()) if active else None
            if k == "waiting" and (not active or not old["waiting_since"]):
                m = d.messages.c
                fields["waiting_reference_message_id"] = (
                    c.scalar(
                        select(m.id)
                        .join(d.threads)
                        .where(d.threads.c.conversation_id == cid, ~m.gone)
                        .order_by(m.internal_date.desc(), m.external_id.desc())
                    )
                    if active
                    else None
                )
        if "reminder" in fields:
            rem = fields.pop("reminder")
            c.execute(d.reminders.delete().where(d.reminders.c.conversation_id == cid))
            if rem:
                if rem["purpose"] not in ["reply", "follow_up"]:
                    raise HTTPException(422, "Invalid reminder.")
                c.execute(d.reminders.insert().values(conversation_id=cid, **rem))
        if "task_ids" in fields:
            c.execute(d.refs.delete().where(d.refs.c.conversation_id == cid))
            for key in set(fields.pop("task_ids")):
                c.execute(d.refs.insert().values(conversation_id=cid, task_id=key))
        if "links" in fields:
            c.execute(d.links.delete().where(d.links.c.conversation_id == cid))
            for link in fields.pop("links"):
                check_url(link["url"])
                c.execute(d.links.insert().values(conversation_id=cid, **link))
        c.execute(d.convos.update().where(d.convos.c.id == cid).values(**fields, updated_at=d.now()))
        row = cv.summaries(c, [cid])[0]
    gmail.touch()
    return row


@app.put("/api/messages/{mid}/star")
def star(mid: str, data: dict):
    with d.engine.begin() as c:
        c.execute(d.stars.delete().where(d.stars.c.message_id == mid))
        if data.get("starred"):
            c.execute(d.stars.insert().values(message_id=mid))
    gmail.touch()


@app.get("/api/inline/{mid}/{key}")
def inline_image(mid: str, key: str):
    with d.engine.connect() as c:
        msg = cv.get(c, d.messages, mid)
    try:
        image = gmail.inline_image(msg, key)
    except Exception:
        raise HTTPException(502, "Embedded image unavailable") from None
    if not image:
        raise HTTPException(404)
    data, mime = image
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@app.get("/api/messages/{mid}/files/{index}")
def file(mid: str, index: int):
    with d.engine.connect() as c:
        msg = cv.get(c, d.messages, mid)
        files = msg["attachments"] or []
        if not 0 <= index < len(files):
            raise HTTPException(404)
        item = files[index]
    try:
        api = auth.service(gmail.get_account(msg["account_id"])).users().messages()
        if item["attachment"]:
            data = gmail.run(
                api.attachments().get(userId="me", messageId=msg["external_id"], id=item["attachment"])
            )["data"]
        else:
            root = gmail.run(api.get(userId="me", id=msg["external_id"], format="full"))["payload"]
            data = next(
                p["body"]["data"] for p in reader.parts(root) if p.get("partId", "") == item["part"]
            )
    except Exception:
        raise HTTPException(502, "Attachment unavailable") from None
    return Response(
        reader.decode(data),
        media_type="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(item["name"], safe="")},
    )


@app.post("/api/settings")
def settings(data: dict):
    with d.engine.begin() as c:
        for key, value in data.items():
            if key.startswith("label_visibility:"):
                aid = key.removeprefix("label_visibility:")
                cv.get(c, d.accounts, aid)
                names = (
                    c.scalar(select(d.settings.c.value).where(d.settings.c.key == "labels:" + aid)) or {}
                )
                allowed = set(names) | {"INBOX", "SNOOZED", "IMPORTANT"}
                if not isinstance(value, dict) or any(not isinstance(v, bool) for v in value.values()):
                    raise HTTPException(422, "Invalid label visibility")
                # A label may have been deleted in Gmail since the previous edit.
                value = {k: v for k, v in value.items() if k in allowed}
            elif key in ("all_icon", "unsorted_icon"):
                if not isinstance(value, str) or not 1 <= len(value) <= 32:
                    raise HTTPException(422, "Invalid icon")
            elif key.startswith("view:"):
                key = key.lower()
                address = key[5:]
                if (
                    len(address) > 320
                    or address.count("@") != 1
                    or not all(address.split("@"))
                    or value not in ("Original", "Reader", "Plain", None)
                ):
                    raise HTTPException(422, "Invalid sender or display mode")
                if value is None:
                    c.execute(d.settings.delete().where(d.settings.c.key == key))
                    continue
            elif key.startswith("zoom:"):
                domain = key.removeprefix("zoom:")
                if (
                    not domain
                    or len(domain) > 253
                    or "." not in domain
                    or not domain.replace(".", "").replace("-", "").isalnum()
                    or type(value) is not int
                    or not 80 <= value <= 200
                ):
                    raise HTTPException(422, "Invalid domain or zoom")
                key = key.lower()
            elif key == "images":
                if (
                    not isinstance(value, dict)
                    or value.get("mode") not in ("always", "ask", "trusted")
                    or not isinstance(value.get("trusted"), list)
                    or any(not isinstance(x, str) or not x.strip() for x in value["trusted"])
                ):
                    raise HTTPException(422, "Invalid image preferences")
                value = {
                    "mode": value["mode"],
                    "trusted": sorted({x.strip().lower() for x in value["trusted"]}),
                }
            elif key not in ("split", "alerts", "read_on_open") or not isinstance(value, bool):
                raise HTTPException(422, "Unknown preference")
            c.execute(
                insert(d.settings)
                .values(key=key, value=value)
                .on_conflict_do_update(index_elements=["key"], set_={"value": value})
            )
    gmail.touch()


@app.post("/api/projects/order")
def project_order(category: str, ids: list[str]):
    if category not in ("Work", "Personal"):
        raise HTTPException(422, "Invalid project group")
    table = d.projects
    with d.engine.begin() as c:
        group = (table.c.category == category) & table.c.archived_at.is_(None)
        current = set(c.scalars(select(table.c.id).where(group)))
        if len(ids) != len(current) or set(ids) != current:
            raise HTTPException(409, "Projects changed. Refresh before reordering.")
        for position, key in enumerate(ids):
            c.execute(table.update().where(group, table.c.id == key).values(position=position))
    gmail.touch()


@app.post("/api/{collection}")
def organize(collection: str, data: dict):
    if collection not in ("projects", "tasks", "tracks"):
        raise HTTPException(404)
    table = getattr(d, collection)
    key = data.get("id")
    with d.engine.begin() as c:
        prior = cv.get(c, table, key) if key else {}
        vals = {
            k: v
            for k, v in data.items()
            if k in table.c and k not in ("created_at", "updated_at", "id", "slug")
        }
        if collection == "projects" and vals.get("category", "Work") not in ("Work", "Personal"):
            raise HTTPException(422, "Invalid project group")
        if collection == "projects":
            # Ordinary edits (including stale settings forms) must not reset order.
            vals.pop("position", None)
            category = vals.get("category", prior.get("category", "Work"))
            if not key or category != prior["category"]:
                last = c.scalar(select(func.max(table.c.position)).where(table.c.category == category))
                vals["position"] = 0 if last is None else last + 1
        if collection == "tasks":
            if vals.get("url"):
                check_url(vals["url"])
            if not vals.get("external_id"):
                raise HTTPException(422, "Enter a task ID.")
        else:
            vals["name"] = vals.get("name", prior.get("name", "")).strip()
            if not vals["name"]:
                raise HTTPException(422, "Enter a name.")
        if collection == "tracks":
            vals["normalized"] = vals["name"].casefold()
            if key:
                vals.pop("project_id", None)
        if key:
            c.execute(table.update().where(table.c.id == key).values(**vals))
        else:
            if collection == "projects":
                vals.setdefault("icon", "📁")
            if collection in ("projects", "tracks"):
                prefix = ""
                if collection == "tracks":
                    prefix = cv.get(c, d.projects, vals.get("project_id"))["slug"] + "-"
                vals["slug"] = unique_slug(vals["name"], set(c.scalars(select(table.c.slug))), prefix)
            key = d.uid()
            c.execute(table.insert().values(id=key, **vals))
        result = cv.get(c, table, key)
    gmail.touch()
    return result


@app.delete("/api/tracks/{key}")
def remove(key: str, target: str = ""):
    with d.engine.begin() as c:
        track = cv.get(c, d.tracks, key)
        if target and (
            target == key or cv.get(c, d.tracks, target)["project_id"] != track["project_id"]
        ):
            raise HTTPException(422, "Invalid destination")
        c.execute(d.convos.update().where(d.convos.c.track_id == key).values(track_id=target or None))
        c.execute(d.tracks.delete().where(d.tracks.c.id == key))
    gmail.touch()


@app.get("/{path:path}")
def frontend(path: str):
    root = d.ROOT / "frontend/build"
    dest = (root / path).resolve()
    if not dest.is_relative_to(root) or (
        not dest.is_file()
        and path not in ("", "mail", "settings", "whatsapp")
        and not path.startswith(("mail/", "whatsapp/"))
    ):
        raise HTTPException(404)
    return FileResponse(dest if dest.is_file() else root / "index.html")
