"""Desktop OAuth, using a fixed local redirect and Keychain-backed refresh tokens."""

import json
import os
import threading
import time

import httpx
import keyring
from fastapi import HTTPException
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from sqlalchemy import select

from .db import HOME, accounts, engine, uid

CLIENT = HOME / "desktop.json"
ORIGIN = os.getenv("O3LINK_ORIGIN", "http://127.0.0.1:8471")
READ = "https://www.googleapis.com/auth/gmail.readonly"
MODIFY = "https://www.googleapis.com/auth/gmail.modify"
PHOTO_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/contacts.other.readonly",
]
TOKEN = "https://oauth2.googleapis.com/token"
pending = {}
cache = {}
guard = threading.Lock()


def configure(data):
    config = data.get("installed")
    if (
        not config
        or not config.get("client_id", "").endswith(".apps.googleusercontent.com")
        or not config.get("client_secret")
    ):
        raise HTTPException(422, "Choose the JSON for a Google Desktop client.")
    config = {**config, "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": TOKEN}
    if (
        CLIENT.exists()
        and json.loads(CLIENT.read_text())["installed"]["client_id"] != config["client_id"]
    ):
        with engine.connect() as c:
            if c.scalar(select(accounts.c.id)):
                raise HTTPException(409, "Reconnect using the original Desktop client.")
    CLIENT.write_text(json.dumps({"installed": config}))
    CLIENT.chmod(0o600)


def writable(account):
    # Keep the original read-only Keychain item usable until upgrade succeeds.
    return account["credential_key"] == "gmail.modify." + account["id"]


def begin(upgrade="", photos=""):
    if not CLIENT.exists():
        raise HTTPException(422, "Configure a Desktop client first.")
    expected = None
    if upgrade or photos:
        with engine.connect() as c:
            expected = c.scalar(select(accounts.c.email).where(accounts.c.id == (photos or upgrade)))
        if not expected:
            raise HTTPException(404, "Account not found.")
    flow = Flow.from_client_secrets_file(
        str(CLIENT),
        scopes=PHOTO_SCOPES if photos else [MODIFY if upgrade else READ],
        autogenerate_code_verifier=True,
        redirect_uri=ORIGIN + "/oauth/callback",
    )
    url, state = flow.authorization_url(
        prompt="consent" if expected else "consent select_account",
        access_type="offline",
        login_hint=expected,
    )
    pending.clear()
    pending[state] = (flow, time.monotonic() + 600, expected, photos)
    return url


def finish(state, code):
    entry = pending.pop(state, None)
    if not entry or entry[1] < time.monotonic() or not code:
        raise ValueError("Invalid authorization")
    flow = entry[0]
    flow.fetch_token(code=code)
    granted = flow.oauth2session.token.get("scope", [])
    if isinstance(granted, str):
        granted = granted.split()
    if entry[2] and not entry[3] and MODIFY not in granted:
        raise ValueError("Gmail changes were not authorized")
    creds = flow.credentials
    if not creds.refresh_token:
        raise ValueError("No refresh token")
    if aid := entry[3]:
        if not set(PHOTO_SCOPES).issubset(granted):
            raise ValueError("Contact permissions missing")
        identity = (
            httpx.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=15,
            )
            .raise_for_status()
            .json()
        )
        if not identity.get("email_verified") or identity["email"].lower() != entry[2]:
            raise ValueError("Wrong Google account")
        keyring.set_password("o3link", "contacts." + aid, creds.refresh_token)
        with engine.begin() as c:
            c.execute(accounts.update().where(accounts.c.id == aid).values(photos_synced_at=0))
        return aid, True
    profile = (
        httpx.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=15,
        )
        .raise_for_status()
        .json()
    )
    email = profile["emailAddress"].lower()
    if entry[2] and email != entry[2]:
        raise ValueError("Wrong Google account")
    with engine.connect() as c:
        aid = c.scalar(select(accounts.c.id).where(accounts.c.email == email)) or uid()
        if (
            not entry[2]
            and c.scalar(select(accounts.c.credential_key).where(accounts.c.id == aid))
            == "gmail.modify." + aid
        ):
            raise ValueError("Reconnect with Gmail actions enabled")
    key = ("gmail.modify." if entry[2] else "gmail.") + aid
    keyring.set_password("o3link", key, creds.refresh_token)
    with engine.begin() as c:
        if not c.scalar(select(accounts.c.id).where(accounts.c.id == aid)):
            c.execute(accounts.insert().values(id=aid, email=email, credential_key=key, aliases=[email]))
        else:
            c.execute(accounts.update().where(accounts.c.id == aid).values(credential_key=key))
    with guard:
        cache[aid] = creds
    return aid, False


def refresh(key, scopes):
    data = json.loads(CLIENT.read_text())["installed"]
    token = keyring.get_password("o3link", key)
    if not token:
        raise ValueError("Missing refresh token")
    creds = Credentials(
        token=None,
        refresh_token=token,
        token_uri=TOKEN,
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        scopes=scopes,
    )
    creds.refresh(Request())
    return creds


def service(account):
    aid = account["id"]
    with guard:
        creds = cache.get(aid)
        if not creds or not creds.valid:
            creds = refresh(account["credential_key"], [MODIFY if writable(account) else READ])
            cache[aid] = creds
    # The discovery client and its underlying HTTP transport are per worker.
    api = build("gmail", "v1", credentials=creds, cache_discovery=False)
    api._http.http.timeout = 25
    return api
