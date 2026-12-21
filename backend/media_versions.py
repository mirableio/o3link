"""Conservative matching of locally cached WhatsApp quality variants."""

import json
import subprocess
from datetime import datetime
from functools import lru_cache
from statistics import StatisticsError, correlation
from time import monotonic

FRAME = 48 * 48 * 3


def run(command):
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=3,
        check=True,
    ).stdout


@lru_cache(maxsize=256)
def sample(file, mtime, video):
    # Restrict the demuxer and protocols for untrusted attachments.
    source = [
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov" if video else "jpeg_pipe",
        "-i",
        str(file),
    ]
    try:
        meta = json.loads(
            run(
                [
                    "ffprobe",
                    *source,
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height,duration",
                    "-of",
                    "json",
                ]
            )
        )["streams"][0]
        width, height = int(meta["width"]), int(meta["height"])
        duration = float(meta["duration"]) if video else 0
        if not 0 < width * height <= 24_000_000 or video and not 2 <= duration <= 60:
            return None
        frames = 4 if video else 1
        filters = (f"fps={frames}/{duration}," if video else "") + "scale=48:48"
        pixels = run(
            [
                "ffmpeg",
                "-threads",
                "4",
                *source,
                "-vf",
                filters,
                "-frames:v",
                str(frames),
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        if len(pixels) != frames * FRAME:
            return None
        return width, height, duration, pixels
    except OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError:
        return None


def matches(low, high):
    w, h, duration, a = low
    width, height, seconds, b = high
    if width < w * 1.2 or abs(width * h / (w * height) - 1) > 0.01 or abs(duration - seconds) > 0.05:
        return False
    try:
        return all(
            correlation(a[i : i + FRAME], b[i : i + FRAME]) >= 0.999 for i in range(0, len(a), FRAME)
        )
    except StatisticsError:
        return False


def mark_versions(rows, items, cached_file):
    candidates = []
    for row, item in zip(rows, items, strict=True):
        if (
            item["kind"] not in ("image", "video")
            or not row.get("LocalPath")
            or item["text"]
            or item["quote_id"]
            or item["quote"]
            or row.get("IsForwarded")
            or not (item["mine"] or row.get("SenderJID"))
            or (row.get("MimeType") or "").split(";")[0] not in ("image/jpeg", "video/mp4")
        ):
            continue
        file = cached_file(row)
        if not file:
            continue
        try:
            stat = file.stat()
        except OSError:
            continue
        key = (row.get("SenderJID"), item["mine"], item["kind"])
        candidates.append(
            (datetime.fromisoformat(item["at"]), key, stat.st_size, file, stat.st_mtime_ns, item)
        )

    # A second, higher-quality send normally follows the first within seconds.
    # Don't decode an entire album or hold up the reader on very large pages.
    deadline = monotonic() + 1.5
    candidates.sort(key=lambda x: x[0])
    paired = set()
    for i, (at, key, size, file, mtime, item) in enumerate(candidates):
        if item["id"] in paired:
            continue
        for later, other, bigger, path, stamp, hd in candidates[i + 1 :]:
            if monotonic() > deadline:
                return
            if (later - at).total_seconds() > 90:
                break
            if key != other or bigger < size * 1.4 or hd["id"] in paired:
                continue
            video = item["kind"] == "video"
            low = sample(file, mtime, video)
            if low and (high := sample(path, stamp, video)) and matches(low, high):
                item["version_of"] = hd["id"]
                paired.update((item["id"], hd["id"]))
                break
