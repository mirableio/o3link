"""Stable mail URL names. Tracks have a project prefix outside project views."""

import re
import secrets
import unicodedata


def unique_slug(name: str, used: set[str], prefix: str = "") -> str:
    text = unicodedata.normalize("NFKD", name.casefold().replace("&", " and "))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    stem = re.sub(r"[\W_]+", "-", text).strip("-") or ("track" if prefix else "project")
    if re.fullmatch(r"[0-9a-f]{32}", stem):
        stem = "name-" + stem
    base = prefix + stem
    slug = base
    n = 2
    while slug in used or slug in {"all", "unsorted"}:
        slug = f"{base}-{n}"
        n += 1
    return slug


def mail_slug() -> str:
    return "".join(secrets.choice("23456789abcdefghijkmnpqrstuvwxyz") for _ in range(8))
