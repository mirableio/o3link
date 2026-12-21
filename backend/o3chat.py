"""Optional macOS companion. Only the named app opens Desktop's container."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from . import db as d

APP = Path(os.getenv("O3LINK_O3CHAT", "~/Applications/o3chat.app")).expanduser()
KEY = "whatsapp_desktop"
slots = BoundedSemaphore(3)


def enabled():
    with d.engine.connect() as c:
        return bool(c.scalar(select(d.settings.c.value).where(d.settings.c.key == KEY)))


def configure(value: bool):
    with d.engine.begin() as c:
        c.execute(
            insert(d.settings)
            .values(key=KEY, value=value)
            .on_conflict_do_update(index_elements=["key"], set_={"value": value})
        )


def request(operation, params=None, *, output=None, check=False):
    if not APP.is_dir() or (not check and not enabled()):
        return None
    try:
        # LaunchServices gives the helper its own identity for macOS privacy prompts.
        # Pass private files instead of putting contact or message IDs on the command line.
        with slots, TemporaryDirectory() as tmp:
            source = Path(tmp) / "request"
            result = output or Path(tmp) / "result"
            source.write_text(json.dumps({"operation": operation, **(params or {})}))
            result.touch(mode=0o600)
            subprocess.run(
                ["/usr/bin/open", "-n", "-g", "-W", "--stdin", source, "--stdout", result, APP],
                check=True,
                timeout=60 if check else 5,
                capture_output=True,
            )
            if output:
                return result if result.stat().st_size else None
            return json.loads(result.read_bytes())
    except OSError, ValueError, subprocess.SubprocessError:
        return None
