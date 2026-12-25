
"""Parallel SHA-256 with coordinator-owned cache writes."""

import os
import time
import hashlib
import threading

from pathlib import Path
from concurrent.futures import (
    ThreadPoolExecutor, wait, FIRST_COMPLETED
)

import intake
from moth_progress import report

WORKERS = 4
CHUNK = 8 * 1024 * 1024


def identity(stat):
    return [
        stat.st_dev, stat.st_ino, stat.st_size,
        stat.st_mtime_ns, stat.st_ctime_ns
    ]


def read_hash(path, before, advance):
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        if identity(os.fstat(handle.fileno())) != before:
            raise RuntimeError("File changed before hashing")

        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
            advance(len(block))

        if identity(os.fstat(handle.fileno())) != before:
            raise RuntimeError("File changed while hashing")

    if identity(path.stat()) != before:
        raise RuntimeError("File changed while hashing")

    return digest.hexdigest()


def hash_many(paths, cache, label="Hashing models"):
    paths = list(dict.fromkeys(Path(p) for p in paths))

    results = {}
    pending = []
    cached = 0

    for path in paths:
        try:
            before = identity(path.stat())
            key = str(path.resolve())
            entry = cache.get(key, {})
            digest = entry.get("sha256")

            valid = (
                isinstance(digest, str)
                and len(digest) == 64
                and all(c in "0123456789abcdefABCDEF" for c in digest)
                and entry.get("signature") == before[2:]
                and entry.get("file_identity") in (None, before)
            )

            if valid:
                entry["file_identity"] = before
                results[path] = (digest.lower(), before)
                cached += 1
            else:
                pending.append((path, key, before))

        except Exception as exc:
            results[path] = exc

    if not pending:
        report(
            len(paths), len(paths),
            f"{label} · {cached} cached",
            force=True
        )
        return results

    pending.sort(key=lambda item: item[2][2], reverse=True)

    total = sum(before[2] for _, _, before in pending)
    processed = 0
    lock = threading.Lock()
    started = time.monotonic()

    def advance(amount):
        nonlocal processed
        with lock:
            processed += amount

    def progress():
        with lock:
            done = processed

        elapsed = max(time.monotonic() - started, 0.001)
        speed = done / elapsed / 1024**2

        report(
            done, total,
            f"{label} · {len(results)}/{len(paths)} files · "
            f"{done / 1024**3:.2f}/{total / 1024**3:.2f} GiB · "
            f"{speed:.0f} MiB/s · {cached} cached",
            force=True
        )

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {
            pool.submit(read_hash, path, before, advance):
                (path, key, before)
            for path, key, before in pending
        }

        while futures:
            finished, _ = wait(
                futures,
                timeout=0.2,
                return_when=FIRST_COMPLETED
            )

            for future in finished:
                path, key, before = futures.pop(future)

                try:
                    digest = future.result()

                    if identity(path.stat()) != before:
                        raise RuntimeError("File changed after hashing")

                    previous = cache.get(key, {})

                    entry = {
                        "sha256": digest,
                        "signature": before[2:],
                        "file_identity": before
                    }

                    if previous.get("classification_signature") == before:
                        entry.update({
                            k: v for k, v in previous.items()
                            if k.startswith("classification")
                        })

                    cache[key] = entry
                    results[path] = (digest, before)

                except Exception as exc:
                    results[path] = exc

            if finished:
                intake.save_cache(cache)

            progress()

    return results
