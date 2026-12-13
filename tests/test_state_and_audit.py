"""RF-02 (máquina de estados) y RF-08 / RNF-04 (auditoría)."""
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from warrant.domain import TERMINAL_STATES, TRANSITIONS, CaseState
from warrant.errors import WarrantError


@pytest.mark.parametrize("source", list(CaseState))
@pytest.mark.parametrize("target", list(CaseState))
def test_only_declared_transitions_are_allowed(world, source, target):
    world.store.create_case("c", "CLI-001", "PED-001-01", "{}")
    with world.store.engine.begin() as conn:
        conn.execute(text("UPDATE cases SET state=:s"), {"s": source.value})
    if target in TRANSITIONS[source]:
        world.store.transition("c", target)
        assert world.case("c")["state"] == target
    else:
        with pytest.raises(WarrantError):
            world.store.transition("c", target)


def test_terminal_states_have_no_exit():
    assert all(not TRANSITIONS[s] for s in TERMINAL_STATES)


def test_every_event_has_full_chain(world):
    _, case_id = world.submit()
    events = world.audit.events(case_id)
    assert events
    for event in events:
        chain = json.loads(event["chain"])
        assert chain[0] == "CLI-001" and event["subject"] == "CLI-001" and event["scope"]
    refund = next(e for e in events if e["action"] == "reembolso.solicitado")
    assert json.loads(refund["chain"]) == ["CLI-001", "supervisor", "reembolso"]


def test_claim_text_is_not_logged(world):
    _, case_id = world.submit(text="Llegó dañado, mi clave es SECRETO-123")
    assert "SECRETO" not in json.dumps(world.audit.events(case_id))


@pytest.mark.parametrize("statement", ["UPDATE audit_events SET result='x'", "DELETE FROM audit_events"])
def test_log_is_append_only(world, statement):
    world.submit()
    with pytest.raises(DatabaseError), world.store.engine.begin() as conn:
        conn.execute(text(statement))


def test_tampering_is_detected(world):
    world.submit()
    assert world.audit.verify() == (True, None)
    with world.store.engine.begin() as conn:
        conn.execute(text("DROP TRIGGER audit_no_update"))
        conn.execute(text("UPDATE audit_events SET result='manipulado' WHERE seq=2"))
    assert world.audit.verify() == (False, 2)
