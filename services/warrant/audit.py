"""Registro de solo anexar: cada evento incluye el hash del anterior."""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from .identity import Grant
from .store import Store, audit_events, now_iso

GENESIS = "0" * 64
_HASHED = ("seq", "case_id", "action", "subject", "chain", "scope", "result", "detail", "at", "prev_hash")


def _digest(row: dict) -> str:
    payload = json.dumps({k: row[k] for k in _HASHED}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


class AuditLog:
    def __init__(self, store: Store) -> None:
        self.store = store

    def record(self, case_id: str, action: str, grant: Grant, result: str = "ok",
               detail: dict | None = None) -> None:
        """`detail` lleva identificadores y cifras, nunca el texto del cliente ni tokens."""
        for _ in range(20):
            try:
                with self.store.engine.begin() as conn:
                    last = conn.execute(select(audit_events.c.seq, audit_events.c.hash)
                                        .order_by(audit_events.c.seq.desc()).limit(1)).first()
                    row = {
                        "seq": (last.seq + 1) if last else 1,
                        "case_id": case_id, "action": action, "subject": grant.subject,
                        "chain": json.dumps(grant.chain), "scope": " ".join(sorted(grant.scopes)),
                        "result": result, "detail": json.dumps(detail or {}, sort_keys=True, default=str),
                        "at": now_iso(), "prev_hash": last.hash if last else GENESIS,
                    }
                    conn.execute(insert(audit_events).values(**row, hash=_digest(row)))
                return
            except IntegrityError:
                continue  # otro escritor anexó primero
        raise RuntimeError("no se pudo anexar a la auditoría")

    def events(self, case_id: str | None = None) -> list[dict]:
        query = select(audit_events).order_by(audit_events.c.seq)
        if case_id:
            query = query.where(audit_events.c.case_id == case_id)
        with self.store.engine.connect() as conn:
            return [dict(r) for r in conn.execute(query).mappings()]

    def verify(self) -> tuple[bool, int | None]:
        """(íntegro, primer `seq` defectuoso). No detecta recortes por el final: para eso está `head`."""
        previous, expected = GENESIS, 1
        for row in self.events():
            if row["seq"] != expected or row["prev_hash"] != previous or row["hash"] != _digest(row):
                return False, row["seq"]
            previous, expected = row["hash"], expected + 1
        return True, None

    def head(self) -> dict:
        events = self.events()
        return {"seq": events[-1]["seq"], "hash": events[-1]["hash"]} if events else {"seq": 0, "hash": GENESIS}
