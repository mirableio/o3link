"""Start the optional WhatsApp follower independently of the web server."""

import hashlib
import subprocess
import time

from fastapi import HTTPException

from . import wacli


def start():
    if wacli.connected():
        return "WhatsApp sync is already running."
    try:
        status = wacli.call("doctor", timeout=3)
    except HTTPException as exc:
        return f"Skipping WhatsApp sync. {exc.detail}"
    if not status.get("authenticated") or status.get("session_revoked"):
        return "Skipping WhatsApp sync. Run wacli auth to link WhatsApp."
    store = status["store_dir"]
    session = "o3link-wacli-" + hashlib.sha256(store.encode()).hexdigest()[:12]

    def running():
        return (
            subprocess.run(["tmux", "has-session", "-t", "=" + session], capture_output=True).returncode
            == 0
        )

    if running():
        return f"WhatsApp sync is running but not responding yet. Check tmux attach -t {session}"
    if status.get("lock_held"):
        return "WhatsApp archive is busy. Leaving the existing process alone."
    subprocess.run(
        [
            "tmux",
            "new-session",
            "-d",
            "-s",
            session,
            wacli.BIN,
            "--store",
            store,
            "sync",
            "--follow",
            "--presence-mode",
            "quiet",
            "--max-reconnect",
            "0",
        ],
        check=True,
    )
    for _ in range(12):
        time.sleep(0.25)
        if wacli.connected():
            return f"WhatsApp sync connected. Session {session}"
        if not running():
            return "WhatsApp sync exited. Run wacli sync --follow for details."
    return f"WhatsApp sync is still connecting. Check tmux attach -t {session}"


if __name__ == "__main__":
    print(start())
