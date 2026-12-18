"""Mailbox-specific Google photo matches. No email-body URLs enter this cache."""

import asyncio
from collections import defaultdict
from threading import Lock
from urllib.parse import urlsplit

import httpx
import keyring
from fastapi import HTTPException, Response
from sqlalchemy import select

from . import auth
from . import db as d

DAY = 86_400_000
locks = defaultdict(Lock)
errors = {}
retry = {}
p = d.photos
a = d.accounts


def google_image(url):
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.netloc.endswith(".googleusercontent.com") and not u.username
    except ValueError:
        return False


def matches(client):
    result = {}
    # Prefer saved contacts. Ask for profile photos as well as manually set photos.
    for path, key, mask in [
        ("people/me/connections", "connections", "personFields"),
        ("otherContacts", "otherContacts", "readMask"),
    ]:
        params = {mask: "emailAddresses,photos", "pageSize": "1000"}
        if key == "otherContacts":
            params["sources"] = ["READ_SOURCE_TYPE_CONTACT", "READ_SOURCE_TYPE_PROFILE"]
        while True:
            page = client.get(path, params=params).raise_for_status().json()
            for person in page.get(key, []):
                photos = [
                    item
                    for item in person.get("photos", [])
                    if not item.get("default") and google_image(item.get("url", ""))
                ]
                if not photos:
                    continue
                photo = max(photos, key=lambda item: bool(item.get("metadata", {}).get("primary")))
                for item in person.get("emailAddresses", []):
                    if email := item.get("value", "").strip().lower():
                        result.setdefault(email, photo["url"])
            if not page.get("nextPageToken"):
                break
            params["pageToken"] = page["nextPageToken"]
    return result


def sync(aid):
    if not locks[aid].acquire(blocking=False):
        return
    try:
        with d.engine.connect() as c:
            if c.scalar(select(a.c.photos_synced_at).where(a.c.id == aid)) is None:
                return
        creds = auth.refresh("contacts." + aid, auth.PHOTO_SCOPES)
        with httpx.Client(
            base_url="https://people.googleapis.com/v1/",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=20,
        ) as client:
            found = matches(client)
        # Publish both lists together. Unchanged URLs keep their cached bytes.
        with d.engine.begin() as c:
            c.exec_driver_sql("BEGIN IMMEDIATE")
            old = c.execute(select(p.c.id, p.c.email, p.c.url).where(p.c.account_id == aid)).all()
            remove = []
            for row in old:
                if found.get(row.email) == row.url:
                    del found[row.email]
                else:
                    remove.append(row.id)
            if remove:
                c.execute(p.delete().where(p.c.id.in_(remove)))
            if found:
                c.execute(
                    p.insert(),
                    [dict(account_id=aid, email=email, url=url) for email, url in found.items()],
                )
            c.execute(a.update().where(a.c.id == aid).values(photos_synced_at=d.now()))
        errors.pop(aid, None)
        retry.pop(aid, None)
    except Exception as e:
        if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 403:
            errors[aid] = "Check that People API is enabled and both contact permissions were granted."
        else:
            errors[aid] = "Photo refresh failed. Retry or reconnect contacts."
        retry[aid] = d.now() + 3_600_000
    finally:
        locks[aid].release()


async def poll():
    while True:
        with d.engine.connect() as c:
            due = list(c.scalars(select(a.c.id).where(a.c.photos_synced_at < d.now() - DAY)))
        for aid in due:
            if retry.get(aid, 0) <= d.now():
                await asyncio.to_thread(sync, aid)
        await asyncio.sleep(300)


def disconnect(aid):
    with locks[aid]:
        key = "contacts." + aid
        if keyring.get_password("o3link", key):
            keyring.delete_password("o3link", key)
        with d.engine.begin() as c:
            c.execute(a.update().where(a.c.id == aid).values(photos_synced_at=None))
            c.execute(p.delete().where(p.c.account_id == aid))
        errors.pop(aid, None)
        retry.pop(aid, None)


def image(pid):
    with d.engine.connect() as c:
        row = c.execute(select(p).where(p.c.id == pid)).first()
    if not row or not google_image(row.url):
        raise HTTPException(404)
    if row.data:
        return Response(row.data, media_type=row.mime)
    # Never send OAuth credentials to the image host or follow arbitrary redirects.
    try:
        with httpx.stream("GET", row.url, timeout=6) as response:
            response.raise_for_status()
            mime = response.headers.get("content-type", "").split(";")[0]
            if mime not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                raise HTTPException(404)
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > 2_000_000:
                    raise HTTPException(404)
    except httpx.HTTPError:
        raise HTTPException(404) from None
    with d.engine.begin() as c:
        c.execute(p.update().where(p.c.id == pid).values(mime=mime, data=bytes(data)))
    return Response(bytes(data), media_type=mime)
