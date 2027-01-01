"""A disk cache of JSON files: searches, pages and LLM replies are not paid for twice in the same week."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any


class Cache:
    def __init__(self, root: Path, max_age_days: int = 7):
        self.root = root
        self.max_age_seconds = max_age_days * 24 * 60 * 60

    def get(self, kind: str, key: Any) -> Any | None:
        path = self._path(kind, key)
        if not path.exists() or time.time() - path.stat().st_mtime > self.max_age_seconds:
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def put(self, kind: str, key: Any, value: Any) -> None:
        """Writes to a temp file first, so a parallel reader never sees half a file."""
        path = self._path(kind, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False, default=str), encoding="utf-8")
        temp.replace(path)

    def _path(self, kind: str, key: Any) -> Path:
        text = json.dumps(key, sort_keys=True, ensure_ascii=False, default=str)
        digest = hashlib.sha256(text.encode()).hexdigest()[:24]
        return self.root / kind / f"{digest}.json"
