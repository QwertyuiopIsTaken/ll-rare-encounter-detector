"""Persistent, clearable encounter history independent of diagnostic log files."""
import json
from pathlib import Path


class EncounterHistory:
    def __init__(self, path):
        self.path = Path(path)
        self.rows = {}
        self.legacy_session = 0
        self.last_legacy_id = -1

    def load(self, journal=None):
        if self.path.exists():
            try:
                self.rows = {row["key"]: row for row in json.loads(self.path.read_text(encoding="utf-8"))}
            except (OSError, ValueError, KeyError, TypeError):
                self.rows = {}
        elif journal and Path(journal).exists():
            with Path(journal).open(encoding="utf-8") as source:
                for line in source:
                    try:
                        self.ingest(json.loads(line))
                    except (ValueError, TypeError):
                        continue

    def ingest(self, event):
        kind, identifier = event.get("event"), event.get("id")
        if identifier is None and kind in {"shimmer", "legendary", "corrupted"}:
            identifier = f"alert-{event.get('time_unix', 0)}"
        if identifier is None or kind not in {"encounter", "name_checked", "run_clicked", "shimmer", "legendary", "corrupted", "paused"}:
            return None
        if "session_id" not in event and kind == "encounter":
            if identifier <= self.last_legacy_id:
                self.legacy_session += 1
            self.last_legacy_id = identifier
        session = event.get("session_id", f"legacy-{self.legacy_session}")
        key = f"{session}:{identifier}"
        row = self.rows.setdefault(key, {"key": key, "id": identifier, "time": event.get("time_unix", 0),
                                         "name": "unknown", "status": "Encounter heard"})
        name = event.get("name")
        if name and name.casefold() != "unknown":
            row["name"] = name
        if kind == "run_clicked":
            row["status"] = f"Click {event.get('click_number', 1)} sent"
        elif kind in {"shimmer", "legendary", "corrupted", "paused"}:
            row["status"] = kind.title()
        elif kind == "name_checked" and row["status"] == "Encounter heard":
            row["status"] = event.get("name_status", "Name read")
        return key

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(list(self.rows.values()), ensure_ascii=False, indent=2), encoding="utf-8")

    def clear(self):
        self.rows.clear()
        self.save()
