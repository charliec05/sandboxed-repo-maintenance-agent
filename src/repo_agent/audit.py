import json
import time
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional


class AuditLog:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path
        self._events = []  # type: list[Dict[str, Any]]
        self._lock = Lock()

    @property
    def events(self):
        return tuple(self._events)

    def record(self, event: str, **fields: Any) -> None:
        entry = {"timestamp_ms": int(time.time() * 1000), "event": event, **fields}
        with self._lock:
            self._events.append(entry)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, sort_keys=True) + "\n")

