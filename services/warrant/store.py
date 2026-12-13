"""Persistencia: casos, pasos, operaciones con efectos y pedidos. SQLite o PostgreSQL."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Column, Date, Integer, MetaData, Numeric, String, Table, Text, UniqueConstraint,
    create_engine, event, insert, select, text, update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool

from .domain import TRANSITIONS, CaseState, Order, PriorClaim
from .errors import NotFound, WarrantError

metadata = MetaData()

customers = Table("customers", metadata, Column("id", String(64), primary_key=True),
                  Column("masked_name", String(64), nullable=False), Column("tier", String(16), nullable=False))
orders = Table(
    "orders", metadata, Column("id", String(64), primary_key=True), Column("customer_id", String(64), index=True),
    Column("items", String(200)), Column("amount", Numeric(10, 2)), Column("status", String(16)),
    Column("ordered_on", Date), Column("promised_on", Date), Column("delivered_on", Date, nullable=True),
    Column("charges", Integer, default=1),
)
cases = Table(
    "cases", metadata, Column("id", String(64), primary_key=True), Column("customer_id", String(64), index=True),
    Column("order_id", String(64)), Column("claim", Text), Column("state", String(32)),
    Column("category", String(32), nullable=True), Column("message", Text, nullable=True),
    Column("created_at", String(32)), Column("closed_at", String(32), nullable=True),
    Column("risk", String(8), nullable=True), Column("flags", String(200), nullable=True),
    Column("message_status", String(16), nullable=True), Column("traceparent", String(64), nullable=True),
    Column("calls", Integer, nullable=False, default=0), Column("cost_usd", Numeric(12, 6), nullable=False, default=0),
)
# Una fila por invocación de agente: de aquí salen latencia, costo y reintentos (RF-17).
agent_runs = Table(
    "agent_runs", metadata, Column("id", String(32), primary_key=True), Column("case_id", String(64), index=True),
    Column("agent", String(32)), Column("result", String(16)), Column("attempt", Integer),
    Column("duration_ms", Numeric(12, 3)), Column("cost_usd", Numeric(12, 6)), Column("at", String(32)),
)
case_steps = Table(
    "case_steps", metadata, Column("case_id", String(64), primary_key=True), Column("step", String(32), primary_key=True),
    Column("output", Text), Column("finished_at", String(32)),
)
# Una fila por pedido: es la garantía de que un pedido no se reembolsa dos veces.
operations = Table(
    "operations", metadata, Column("key", String(128), primary_key=True), Column("case_id", String(64), index=True),
    Column("status", String(32)), Column("amount", Numeric(10, 2)), Column("approval_id", String(64), nullable=True),
    Column("detail", Text, nullable=True), Column("updated_at", String(32)),
)
audit_events = Table(
    "audit_events", metadata, Column("seq", Integer, primary_key=True, autoincrement=False),
    Column("case_id", String(64), index=True), Column("action", String(64)), Column("subject", String(64)),
    Column("chain", Text), Column("scope", Text), Column("result", String(64)), Column("detail", Text),
    Column("at", String(32)), Column("prev_hash", String(64)), Column("hash", String(64)),
    UniqueConstraint("prev_hash"),
)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def make_engine(url: str) -> Engine:
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):
            conn.execute("PRAGMA busy_timeout=30000")
    return engine


_SQLITE_GUARDS = [
    f"CREATE TRIGGER IF NOT EXISTS audit_no_{op} BEFORE {op.upper()} ON audit_events "
    "BEGIN SELECT RAISE(ABORT, 'el registro de auditoria es de solo anexar'); END"
    for op in ("update", "delete")
]
_PG_GUARDS = [
    "CREATE OR REPLACE FUNCTION audit_append_only() RETURNS trigger AS $$ BEGIN "
    "RAISE EXCEPTION 'el registro de auditoria es de solo anexar'; END $$ LANGUAGE plpgsql",
    "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'audit_guard') THEN "
    "CREATE TRIGGER audit_guard BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events "
    "FOR EACH STATEMENT EXECUTE FUNCTION audit_append_only(); END IF; END $$",
]


class Store:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def init_schema(self) -> None:
        """Varios servicios arrancan a la vez: en PostgreSQL se turnan con un bloqueo."""
        postgres = self.engine.dialect.name == "postgresql"
        with self.engine.begin() as conn:
            if postgres:
                conn.execute(text("SELECT pg_advisory_xact_lock(727274)"))
            metadata.create_all(conn)
            for statement in _PG_GUARDS if postgres else _SQLITE_GUARDS:
                conn.execute(text(statement))

    # --- pedidos ---
    def add_customer(self, customer_id: str, masked_name: str, tier: str = "estandar") -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(customers).values(id=customer_id, masked_name=masked_name, tier=tier))

    def add_order(self, order: Order) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(orders).values(**order.model_dump()))

    def has_data(self) -> bool:
        with self.engine.connect() as conn:
            return conn.execute(select(customers.c.id).limit(1)).first() is not None

    def get_order(self, customer_id: str, order_id: str) -> Order:
        with self.engine.connect() as conn:
            row = conn.execute(select(orders).where(
                orders.c.id == order_id, orders.c.customer_id == customer_id)).mappings().first()
        if not row:
            raise NotFound("pedido no encontrado")
        return Order(**row)

    def list_orders(self, customer_id: str, limit: int = 20) -> list[Order]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(orders).where(orders.c.customer_id == customer_id)
                                .order_by(orders.c.ordered_on.desc()).limit(limit)).mappings().all()
        return [Order(**r) for r in rows]

    def prior_claims(self, customer_id: str, exclude_case: str | None = None) -> list[PriorClaim]:
        query = select(cases).where(cases.c.customer_id == customer_id).order_by(cases.c.created_at)
        with self.engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        return [PriorClaim(case_id=r["id"], order_id=r["order_id"], state=r["state"])
                for r in rows if r["id"] != exclude_case]

    # --- casos ---
    def create_case(self, case_id: str, customer_id: str, order_id: str, claim: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(cases).values(
                id=case_id, customer_id=customer_id, order_id=order_id, claim=claim,
                state=CaseState.RECEIVED, created_at=now_iso()))

    def get_case(self, case_id: str) -> dict:
        with self.engine.connect() as conn:
            row = conn.execute(select(cases).where(cases.c.id == case_id)).mappings().first()
        if not row:
            raise NotFound("caso no encontrado")
        return dict(row)

    def transition(self, case_id: str, target: CaseState, **fields) -> None:
        current = CaseState(self.get_case(case_id)["state"])
        if target not in TRANSITIONS[current]:
            raise WarrantError(f"transición no permitida: {current} -> {target}")
        if not TRANSITIONS[target]:
            fields["closed_at"] = now_iso()
        with self.engine.begin() as conn:
            done = conn.execute(update(cases).where(cases.c.id == case_id, cases.c.state == current)
                                .values(state=target, **fields))
            if done.rowcount != 1:
                raise WarrantError("el caso cambió mientras se procesaba")

    def get_step(self, case_id: str, step: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(case_steps.c.output).where(
                case_steps.c.case_id == case_id, case_steps.c.step == step)).first()
        return json.loads(row[0]) if row else None

    def save_step(self, case_id: str, step: str, output: dict) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(case_steps).values(
                case_id=case_id, step=step, output=json.dumps(output), finished_at=now_iso()))

    def annotate(self, case_id: str, **fields) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(cases).where(cases.c.id == case_id).values(**fields))

    def list_cases(self, **where) -> list[dict]:
        query = select(cases).order_by(cases.c.created_at)
        for column, value in where.items():
            query = query.where(cases.c[column] == value)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(query).mappings()]

    # --- consumo ---
    def consume(self, case_id: str, cost) -> tuple[int, object]:
        """Cuenta una invocación ANTES de hacerla. Persiste: reanudar no reinicia el presupuesto."""
        with self.engine.begin() as conn:
            conn.execute(update(cases).where(cases.c.id == case_id)
                         .values(calls=cases.c.calls + 1, cost_usd=cases.c.cost_usd + cost))
            row = conn.execute(select(cases.c.calls, cases.c.cost_usd).where(cases.c.id == case_id)).one()
        return row.calls, row.cost_usd

    def add_cost(self, case_id: str, cost) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(cases).where(cases.c.id == case_id).values(cost_usd=cases.c.cost_usd + cost))

    def record_run(self, case_id: str, agent: str, result: str, attempt: int, duration_ms: float, cost) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(agent_runs).values(
                id=uuid.uuid4().hex, case_id=case_id, agent=agent, result=result, attempt=attempt,
                duration_ms=round(duration_ms, 3), cost_usd=cost, at=now_iso()))

    def rows(self, table: Table) -> list[dict]:
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(select(table)).mappings()]

    # --- operaciones con efectos ---
    def claim_operation(self, key: str, case_id: str, amount) -> dict | None:
        """Reserva la operación antes de llamar fuera. Devuelve la fila previa si ya existía."""
        values = dict(case_id=case_id, status="enviando", amount=amount, approval_id=None,
                      detail=None, updated_at=now_iso())
        try:
            with self.engine.begin() as conn:
                conn.execute(insert(operations).values(key=key, **values))
            return None
        except IntegrityError:
            with self.engine.begin() as conn:
                # Una operación rechazada no produjo efectos: otro intento puede tomarla.
                taken = conn.execute(update(operations).where(
                    operations.c.key == key, operations.c.status == "denegado").values(**values))
                if taken.rowcount == 1:
                    return None
            return self.get_operation(key)

    def get_operation(self, key: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(operations).where(operations.c.key == key)).mappings().first()
        return dict(row) if row else None

    def update_operation(self, key: str, status: str, approval_id: str | None = None,
                         detail: str | None = None) -> None:
        values = {"status": status, "detail": detail, "updated_at": now_iso()}
        if approval_id:
            values["approval_id"] = approval_id
        with self.engine.begin() as conn:
            conn.execute(update(operations).where(operations.c.key == key).values(**values))
