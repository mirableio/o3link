"""Resolve mail identities locally. Only public website domains reach Google S2."""

import asyncio
import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import tldextract
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from . import db as d

rules = json.loads(Path(__file__).with_name("sender_icons.json").read_text())
# Keep personal overrides out of the checkout.
overrides = d.HOME / "sender_icons.json"
if overrides.exists():
    custom = json.loads(overrides.read_text())
    for group in ("senders", "domains"):
        rules[group].update({key.lower(): value for key, value in custom.get(group, {}).items()})

# Use the bundled suffix list, without downloading updates during search.
extract = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=())
DAY = 86400000
cache = d.sender_icons
limit = asyncio.Semaphore(4)
pending: dict[str, asyncio.Task] = {}
log = logging.getLogger(__name__)


@lru_cache(maxsize=4096)
def website(host: str) -> str:
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""
    if len(host) > 253 or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z0-9-]+", host):
        return ""
    return extract(host).top_domain_under_public_suffix


def source(address: str, photo: str | None) -> str | None:
    address = address.lower()
    host = address.partition("@")[2]
    if address in rules["senders"]:
        target = rules["senders"][address]
    else:
        if photo:
            return "/api/photos/" + photo
        target = website(host)
        if not target:
            return None
        while host != target and host not in rules["domains"] and "." in host:
            host = host.partition(".")[2]
        target = rules["domains"].get(host, target)
    if target in ("docs", "calendar"):
        return f"/services/{target}.google.com.png"
    if target and website(target) == target:
        return "/api/icons/" + target
    return None


def for_thread(senders: dict[str, str | None], calendar: bool) -> str | None:
    if calendar and not any(email.lower() in rules["senders"] for email in senders):
        return "/services/calendar.google.com.png"
    # Summaries preserve first appearance and exclude our own replies.
    sources = set()
    for email, photo in senders.items():
        icon = source(email, photo)
        if icon and icon.startswith("/api/photos/"):
            return icon
        sources.add(icon)
    # Only use a service icon when all external senders agree.
    return sources.pop() if len(sources) == 1 else None


async def download(client: httpx.AsyncClient, domain: str) -> bytes | None:
    url = "https://www.google.com/s2/favicons"
    params = {"domain": domain, "sz": "64"}
    async with client.stream("GET", url, params=params) as first:
        if not first.is_redirect:
            return await png(first)
        location = first.headers["location"]
    dest = urlsplit(location)
    if dest.scheme != "https" or not re.fullmatch(r"t[0-9]+\.gstatic\.com", dest.netloc):
        return None
    async with client.stream("GET", location) as response:
        return await png(response)


async def png(response: httpx.Response) -> bytes | None:
    # S2 returns an image of a generic globe with a 404 for missing icons.
    if response.status_code == 404:
        return None
    response.raise_for_status()
    if response.headers.get("content-type") != "image/png":
        return None
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data.extend(chunk)
        if len(data) > 128_000:
            return None
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        if all(1 < int.from_bytes(data[i : i + 4], "big") <= 256 for i in (16, 20)):
            return bytes(data)
    return None


def store(domain, data, ttl):
    values = {"refresh_at": d.now() + ttl}
    if data:
        values["data"] = data
    # Preserve the last good image even if refresh fails.
    with d.engine.begin() as c:
        c.execute(
            insert(cache)
            .values(domain=domain, **values)
            .on_conflict_do_update(index_elements=[cache.c.domain], set_=values)
        )


async def refresh(domain: str):
    try:
        async with limit, httpx.AsyncClient(timeout=5) as client:
            try:
                data = await download(client, domain)
                ttl = (90 if data else 7) * DAY
            except httpx.HTTPError:
                data, ttl = None, 15 * 60_000
        await asyncio.to_thread(store, domain, data, ttl)
        return data
    except Exception:
        log.exception("Sender icon refresh failed")
        return None
    finally:
        pending.pop(domain, None)


async def image(domain: str) -> bytes | None:
    if not domain or website(domain) != domain:
        return None
    with d.engine.connect() as c:
        row = c.execute(select(cache).where(cache.c.domain == domain)).first()
    if row and row.refresh_at > d.now():
        return row.data
    if domain not in pending:
        pending[domain] = asyncio.create_task(refresh(domain))
    if row and row.data:
        return row.data
    return await asyncio.shield(pending[domain])
