from __future__ import annotations

import hashlib
import json
import zlib
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


def stable_int(*parts: object) -> int:
    """Deterministic hash (unlike hash(), stable across runs)."""
    return zlib.crc32("|".join(str(p) for p in parts).encode())


def stable_hex(length: int, *parts: object) -> str:
    """Deterministic hex id; use >=12 chars where millions of ids must not collide."""
    data = "|".join(str(p) for p in parts).encode()
    return hashlib.blake2b(data, digest_size=(length + 1) // 2).hexdigest()[:length]


def pick(options: list[Any], *parts: object) -> Any:
    return options[stable_int(*parts) % len(options)]


def date_range(start: date, end: date) -> Iterable[date]:
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def epoch_ms(ts: datetime) -> int:
    return int(ts.timestamp() * 1000)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
