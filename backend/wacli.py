"""Fixed CLI operations only. The external sync owns the archive and session."""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
from threading import Lock

from fastapi import HTTPException

from . import o3chat

BIN = os.environ.get("O3LINK_WACLI") or shutil.which("wacli") or "/opt/homebrew/bin/wacli"


def call(*args: str, write=False, timeout=8):
    command = [BIN, "--json", *([] if write else ["--read-only"]), *args]
    try:
        r = subprocess.run(command, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if r.returncode:
            if "cursor" in r.stderr.decode(errors="ignore").lower():
                raise HTTPException(409, "History changed. Reload the conversation to continue.")
            raise HTTPException(
                502,
                "WhatsApp action could not be confirmed. Refresh before retrying."
                if write
                else "WhatsApp data unavailable. Check wacli and its local archive.",
            )
        return json.loads(r.stdout)["data"]
    except FileNotFoundError:
        raise HTTPException(503, "Install wacli or set O3LINK_WACLI to its executable.") from None
    except OSError, ValueError, KeyError, subprocess.TimeoutExpired:
        raise HTTPException(503, "No response from wacli. Refresh to check the latest state.") from None


def store():
    return call("messages", "changes", "--checkpoint")["store_id"]


def connected():
    try:
        return bool(call("sync", "health", timeout=3))
    except HTTPException:
        return False


def show(chat, mid):
    m = call("messages", "show", "--chat", chat, "--id", mid)
    if not m or m["ChatJID"] != chat or m["MsgID"] != mid:
        raise HTTPException(404, "Message unavailable")
    return m


class Directory:
    def __init__(self):
        self.contacts = {}
        self.saved = {}
        self.rosters = {}
        self.aliases = {}
        self.desktop = {}
        self.photos = {}
        self.photo_ids = {}
        self.until = 0
        self.lock = Lock()

    def load(self):
        with self.lock:
            if time.monotonic() < self.until:
                return
            self.desktop = o3chat.request("identities") or {}
            photos, photo_ids = {}, {}
            for jid, encoded in self.desktop.pop("photos", {}).items():
                image = base64.b64decode(encoded)
                key = hashlib.sha256(image).hexdigest()
                photos[key] = image
                photo_ids[jid] = key
            self.photos, self.photo_ids = photos, photo_ids
            try:
                rows = call("contacts", "search", "@", "--limit", "50000") or []
            except HTTPException:
                rows = []
            self.contacts = {x["jid"]: x["name"] for x in rows if x.get("name")}
            self.saved = {
                x["jid"]: x.get("system_name") or x.get("alias")
                for x in rows
                if x.get("system_name") or x.get("alias")
            }
            self.rosters.clear()
            self.aliases = {}
            self.until = time.monotonic() + 300

    def resolve(self, ids):
        self.load()
        with self.lock:
            missing = [
                x for x in ids if x and x.endswith(("@s.whatsapp.net", "@lid")) and x not in self.aliases
            ]
            for i in range(0, len(missing), 180):
                try:
                    pairs = call("contacts", "resolve", *missing[i : i + 180])
                except HTTPException:
                    return
                for p in pairs:
                    k = p["input"]
                    self.aliases[k] = (
                        (p["phone"] + "@s.whatsapp.net" if k.endswith("@lid") else p["lid"])
                        if p["resolved"]
                        else ""
                    )

    def roster(self, chat):
        if not chat or not chat.endswith("@g.us"):
            return {}
        with self.lock:
            if chat not in self.rosters:
                try:
                    rows = call("groups", "participants", "list", "--jid", chat, timeout=2)
                except HTTPException:
                    rows = []
                self.rosters[chat] = {
                    x["user_jid"]: (x.get("label") or "").strip()
                    for x in rows or []
                    if x.get("user_jid") and x.get("group_jid") == chat
                }
            return self.rosters[chat]

    def member_phone(self, roster, jid, name):
        # Only show numbers visible in this group snapshot, never a private LID.
        other = self.aliases.get(jid, "")
        contacts = self.desktop.get("contacts", {})
        if not name or any(k in contacts or k in self.saved for k in (jid, other)):
            return ""
        for key in (jid, other):
            if key in roster and key.endswith("@s.whatsapp.net"):
                digits = key.split("@")[0]
                if digits.isdigit() and digits != "".join(c for c in name if c.isdigit()):
                    return "+" + digits
        return ""

    def avatar(self, jid):
        return self.photo_ids.get(jid) or self.photo_ids.get(self.aliases.get(jid, ""), "")

    def profile_name(self, jid):
        """Show a second line only for a saved contact with a distinct profile."""
        other = self.aliases.get(jid, "")
        contacts = self.desktop.get("contacts", {})
        saved = contacts.get(jid) or contacts.get(other) or self.saved.get(jid) or self.saved.get(other)
        if not saved:
            return ""
        push = self.desktop.get("push", {})
        profile = (push.get(jid) or push.get(other) or "").strip()
        if not profile or " ".join(profile.casefold().split()) == " ".join(saved.casefold().split()):
            return ""
        return profile

    def name(self, jid, hint=""):
        other = self.aliases.get(jid, "")
        for names in [
            self.desktop.get("contacts", {}),
            self.saved,
            self.contacts,
            self.desktop.get("businesses", {}),
            self.desktop.get("push", {}),
        ]:
            label = names.get(jid) or names.get(other)
            if label:
                return label
        if hint and "@" not in hint:
            return hint
        phone = other if jid.endswith("@lid") else jid
        return "+" + phone.split("@")[0] if phone.endswith("@s.whatsapp.net") else "Unknown contact"

    def attachments(self, chat, ids, output=None):
        if not ids:
            return None
        self.resolve({chat})
        params = {"chats": [chat, self.aliases.get(chat) or chat], "ids": ids}
        return o3chat.request("media" if output else "available", params, output=output)
