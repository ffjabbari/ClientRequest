"""Inputs besides the screen (iteration.001): DailyNotes notes labeled ClientRequest, read from DailyNotes' table (exact text, no
screen reading). Only what changed since the last look counts, so a long note is never re-read as new."""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Any


def note_text(n: dict) -> str:
    items = [("[x] " if i.get("done") else "") + str(i.get("text", "")) for i in (n.get("items") or [])]
    return "\n".join(x for x in [str(n.get("title", "")), str(n.get("body", "")), *items] if x.strip())


@dataclass
class LabeledNotes:
    """Notes with the label (DailyNotes keeps labels lowercase), polled every `every` seconds. Notes already there when the session
    starts are the baseline: only lines added afterwards are new."""
    query: Any                      # () -> list of DailyNotes items (PK USER#fred, SK NOTE#...)
    label: str = "clientrequest"
    every: float = 10.0
    seen: dict = field(default_factory=dict)
    last: float = 0.0
    started: bool = False
    last_items: list = field(default_factory=list)

    def changes(self, now: float | None = None) -> list[dict]:
        """[{"note_id", "title", "new": the added lines, "text": the whole note}] since the last call."""
        now = time.monotonic() if now is None else now
        if self.started and now - self.last < self.every:
            return []
        self.last = now
        out = []
        self.last_items = self.query()
        for n in self.last_items:
            if n.get("deleted_at") or self.label not in [str(x).lower() for x in (n.get("labels") or [])]:
                continue
            text, nid = note_text(n), n.get("id", "")
            before = self.seen.get(nid)
            self.seen[nid] = text
            if not self.started or before == text:
                continue
            old = set((before or "").splitlines())
            new = "\n".join(x for x in text.splitlines() if x.strip() and x not in old)
            if new:
                out.append({"note_id": nid, "title": n.get("title", ""), "new": new, "text": text})
        self.started = True
        return out


def dailynotes_query(profile: str, region: str, table: str = "dailynotes"):
    """Read Fred's notes with the Mac's ClientRequest identity (read-only on his notes)."""
    import boto3
    from boto3.dynamodb.conditions import Key
    t = boto3.Session(profile_name=profile, region_name=region).resource("dynamodb").Table(table)

    def query() -> list[dict]:
        items, start = [], None
        while True:
            r = t.query(KeyConditionExpression=Key("PK").eq("USER#fred") & Key("SK").begins_with("NOTE#"),
                        ProjectionExpression="id, title, body, #i, labels, deleted_at, link", ExpressionAttributeNames={"#i": "items"},
                        **({"ExclusiveStartKey": start} if start else {}))
            items += r["Items"]
            start = r.get("LastEvaluatedKey")
            if not start:
                return items
    return query
