
"""Bounded concurrent metadata retrieval."""

import time
import threading
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import json
import intake

CACHE = Path(__file__).resolve().parent / "library" / "metadata-cache.db"
WORKERS = 4
POSITIVE_TTL = 30 * 86400
NEGATIVE_TTL = 86400

_gate = threading.Lock()
_next_request = 0.0


def wait_for_slot():
    global _next_request

    while True:
        with _gate:
            now = time.monotonic()

            if now >= _next_request:
                _next_request = now + 0.25
                return

            delay = _next_request - now

        time.sleep(min(delay, 1.0))


def defer_requests(seconds):
    global _next_request

    with _gate:
        _next_request = max(
            _next_request,
            time.monotonic() + seconds
        )


def retry_delay(response):
    value = response.headers.get("Retry-After", "")

    try:
        return max(1.0, float(value))
    except ValueError:
        try:
            return max(
                1.0,
                (
                    parsedate_to_datetime(value)
                    - datetime.now(timezone.utc)
                ).total_seconds()
            )
        except Exception:
            return 10.0


def fetch(digest):
    import loom
    import requests
    import os

    headers = {"User-Agent": "ModelMoth/0.1"}
    token = os.environ.get("CIVITAI_API_KEY")

    if token:
        headers["Authorization"] = f"Bearer {token}"

    def get(path):
        for attempt in range(2):
            wait_for_slot()

            response = requests.get(
                loom.API + path,
                headers=headers,
                timeout=(5, 15)
            )

            if response.status_code == 429:
                delay = retry_delay(response)
                defer_requests(delay)

                if delay <= 15 and attempt == 0:
                    continue

            response.raise_for_status()
            return response.json()

    try:
        version = get(
            f"/model-versions/by-hash/{digest}"
        )
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return "missing", None
        return "unavailable", None
    except Exception:
        return "unavailable", None

    try:
        model_id = version.get("modelId")

        if not model_id:
            return "unavailable", None

        model = get(f"/models/{model_id}")

        return "found", {
            "model_id": model_id,
            "version_id": version.get("id"),
            "name": model.get("name", ""),
            "type": model.get("type", ""),
            "base": version.get("baseModel", "")
        }

    except Exception:
        return "unavailable", None


def lookup_many(digests, progress=None):
    digests = list(dict.fromkeys(digests))

    if not digests:
        return {}

    CACHE.parent.mkdir(parents=True, exist_ok=True)

    results = {}
    pending = []

    with sqlite3.connect(CACHE, timeout=10) as con:
        con.execute(
            """CREATE TABLE IF NOT EXISTS metadata (
                digest TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                payload TEXT,
                checked REAL NOT NULL
            )"""
        )

        for digest in digests:
            row = con.execute(
                "SELECT status, payload, checked FROM metadata WHERE digest=?",
                (digest,)
            ).fetchone()

            if row:
                status, payload, checked = row
                ttl = POSITIVE_TTL if status == "found" else NEGATIVE_TTL

                if time.time() - checked < ttl:
                    results[digest] = (
                        json.loads(payload) if payload else None
                    )
                    continue

            pending.append(digest)

        cached = len(results)

        if progress:
            progress(cached, len(digests), cached)

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = {
                pool.submit(fetch, digest): digest
                for digest in pending
            }

            for future in as_completed(futures):
                digest = futures[future]

                try:
                    status, payload = future.result()
                except Exception:
                    status, payload = "unavailable", None

                results[digest] = payload

                if status in {"found", "missing"}:
                    con.execute(
                        "INSERT OR REPLACE INTO metadata VALUES (?, ?, ?, ?)",
                        (
                            digest, status,
                            json.dumps(payload) if payload else None,
                            time.time()
                        )
                    )
                    con.commit()

                if progress:
                    progress(
                        len(results), len(digests), cached
                    )

    return results
