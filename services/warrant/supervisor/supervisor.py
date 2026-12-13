"""Máquina de estados del caso. Cada paso se persiste; reanudar nunca repite efectos."""

from __future__ import annotations

import contextvars
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as StepTimeout
from datetime import date
from decimal import Decimal
from pathlib import Path

from opentelemetry import trace

from ..agents.base import COMMUNICATION, ORDERS, POLICY, REFUND, RISK, TRIAGE, AgentSpec
from ..agents.communication import CommunicationAgent
from ..agents.model_agents import ModelCommunication, ModelRisk, ModelTriage
from ..agents.orders import OrdersAgent
from ..agents.policy import PolicyAgent
from ..agents.refund import RefundAgent
from ..agents.risk import RiskAgent
from ..agents.triage import TriageAgent
from ..audit import AuditLog
from ..budget import Budget
from ..domain import (
    TERMINAL_STATES, CaseState, ClaimRequest, Decision, Draft, GatewayResult, GatewayStatus,
    KnowledgeAnswer, OrderContext, Outcome, RiskResult, TriageResult,
)
from ..errors import (
    AuthError, BudgetExceeded, CaseRevoked, Conflict, NotFound, TransientError, UnknownOutcome, WarrantError,
)
from ..identity import Grant, TokenIssuer
from ..integrations.gateway import ActionGateway
from ..integrations.knowledge import KnowledgeBase
from ..integrations.orders import OrdersGateway
from ..llm import ChatModel, metered
from ..policy import RefundPolicy
from ..store import Store
from ..telemetry import propagator

API_AUDIENCE = "warrant-api"
SUPERVISOR = "supervisor"
CUSTOMER_SCOPES = frozenset(
    {"reclamo:leer", "pedidos:leer", "reclamos:leer", "politicas:leer", "reembolso:emitir"})

_PROGRESS = [CaseState.RECEIVED, CaseState.TRIAGED, CaseState.ORDER_FETCHED,
             CaseState.POLICY_CHECKED, CaseState.DECIDED]

RISK_RULES = Path("policies") / "risk.yaml"
BUDGET = Path("policies") / "budget.yaml"


class Supervisor:
    def __init__(self, *, store: Store, audit: AuditLog, issuer: TokenIssuer, orders: OrdersGateway,
                 knowledge: KnowledgeBase, gateway: ActionGateway, policy: RefundPolicy,
                 today: Callable[[], date] = date.today, sleep: Callable[[float], None] = time.sleep,
                 attempts: int = 3, risk_rules: Path | None = None, step_timeout: float = 15,
                 tracer_provider=None, budget: Budget | None = None, model: ChatModel | None = None,
                 triage: TriageAgent | None = None) -> None:
        self.store, self.audit, self.issuer, self.policy = store, audit, issuer, policy
        self.today, self.sleep, self.attempts = today, sleep, attempts
        self.gateway = gateway
        self.triage = triage or TriageAgent()
        self.orders = OrdersAgent(orders)
        self.knowledge = PolicyAgent(knowledge)
        self.refunds = RefundAgent(gateway, issuer.verifier)
        self.risk_file = risk_rules or Path(__file__).resolve().parents[3] / RISK_RULES
        self.risk = RiskAgent(orders, self.risk_file)
        self.communication = CommunicationAgent()
        self.budget = budget or Budget.load(Path(__file__).resolve().parents[3] / BUDGET)
        if model is not None:  # sin modelo, los agentes deciden por reglas
            self.triage = ModelTriage(model)
            self.risk = ModelRisk(orders, self.risk_file, model)
            self.communication = ModelCommunication(model)
        self.step_timeout = step_timeout
        self.tracer = trace.get_tracer("warrant", tracer_provider=tracer_provider)
        self._pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="agente")
        self._locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

    # --- entrada ---
    def open_case(self, token: str, claim: ClaimRequest) -> str:
        grant = self._customer(token)
        case_id = f"CASE-{uuid.uuid4().hex[:16]}"
        with self.tracer.start_as_current_span("caso", attributes={
                "warrant.case_id": case_id, "warrant.subject": grant.subject}):
            carrier: dict[str, str] = {}
            propagator.inject(carrier)
            self.store.create_case(case_id, grant.subject, claim.order_id, claim.model_dump_json())
            self.store.annotate(case_id, traceparent=carrier.get("traceparent"))
            self.audit.record(case_id, "caso.creado", grant, detail={"order_id": claim.order_id})
        return case_id

    def submit(self, token: str, claim: ClaimRequest) -> str:
        case_id = self.open_case(token, claim)
        self.process(token, case_id)
        return case_id

    def _customer(self, token: str) -> Grant:
        grant = self.issuer.verifier.verify(token, API_AUDIENCE)
        grant.require("reclamo:leer")
        if grant.actors:
            raise AuthError("se requiere el token del propio cliente")
        return grant

    def owned_case(self, token: str, case_id: str) -> dict:
        grant = self._customer(token)
        case = self.store.get_case(case_id)
        if case["customer_id"] != grant.subject:
            raise NotFound("caso no encontrado")
        return case

    # --- ejecución ---
    def process(self, token: str, case_id: str) -> CaseState:
        """Avanza el caso hasta donde pueda. Sirve igual para empezar que para reanudar."""
        with self._locks[case_id]:
            case = self.owned_case(token, case_id)
            if CaseState(case["state"]) in TERMINAL_STATES:
                return CaseState(case["state"])
            grant = self._customer(token)
            with self._case_span(case, "supervisor"):
                self._guarded(case, grant)
            return CaseState(self.store.get_case(case_id)["state"])

    def _case_span(self, case: dict, name: str):
        """Todo lo del caso, incluidas las reanudaciones, cuelga de la traza guardada."""
        parent = propagator.extract({"traceparent": case.get("traceparent") or ""})
        return self.tracer.start_as_current_span(
            name, context=parent, attributes={"warrant.case_id": case["id"]})

    def _guarded(self, case: dict, grant: Grant) -> None:
            case_id = case["id"]
            try:
                own = self._delegate(case_id, grant, SUPERVISOR, API_AUDIENCE, set(grant.scopes))
                self._run(case, self.issuer.verifier.verify(own, API_AUDIENCE))
            except TransientError:
                self._escalate(case_id, grant, "herramienta_no_disponible")
            except NotFound:
                self._escalate(case_id, grant, "pedido_no_encontrado")
            except UnknownOutcome:
                self._escalate(case_id, grant, "resultado_desconocido")
            except AuthError:
                self._escalate(case_id, grant, "autorizacion_rechazada")
            except BudgetExceeded:
                self._escalate(case_id, grant, "presupuesto_excedido")
            except CaseRevoked:
                pass  # la revocación ya cerró y auditó el caso
            except WarrantError:
                if CaseState(self.store.get_case(case_id)["state"]) is not CaseState.REVOKED:
                    raise  # solo se tolera que otro proceso lo revocara a mitad de un cambio

    def revoke(self, case_id: str, operator: str, reason: str, reject_approval=None) -> None:
        """Cancela lo pendiente de un caso (RF-18). Un pago ya emitido no se puede revocar.

        No toma el candado del caso: debe actuar mientras otro lo procesa. El orden lo garantiza:
        aquí se cambia el estado y luego se mira la operación; quien paga reserva la operación
        y luego mira el estado.
        """
        case = self.store.get_case(case_id)
        state = CaseState(case["state"])
        if state in TERMINAL_STATES:
            raise Conflict("el caso ya está cerrado")
        key = f"refund:{case['order_id']}"
        operation = self.store.get_operation(key)
        mine = operation if operation and operation["case_id"] == case_id else None
        if state is CaseState.AWAITING_APPROVAL:
            reject_approval(mine["approval_id"])
            if self.gateway.approval(mine["approval_id"]).status is not GatewayStatus.DENIED:
                self.settle_approval(case_id, operator)
                raise Conflict("la aprobación ya se había resuelto")
            self.store.update_operation(key, "denegado", detail="revocado")
        grant = Grant(subject=case["customer_id"], audience=API_AUDIENCE, scopes=frozenset({"caso:revocar"}),
                      actors=(operator,), expires_at=0, token_id="")
        self.store.transition(case_id, CaseState.REVOKED, message="Su caso fue cancelado. Le contactaremos.",
                              message_status="enviado")
        operation = self.store.get_operation(key)
        in_flight = bool(operation and operation["case_id"] == case_id and operation["status"] == "enviando")
        self.audit.record(case_id, "caso.revocado", grant, "pago_en_curso" if in_flight else "ok",
                          {"reason": reason})

    def _ensure_active(self, case_id: str) -> None:
        if CaseState(self.store.get_case(case_id)["state"]) is CaseState.REVOKED:
            raise CaseRevoked("caso revocado")

    def _spend(self, case_id: str, agent: str):
        price = self.budget.price(agent)
        calls, cost = self.store.consume(case_id, price)
        if calls > self.budget.max_calls or cost > self.budget.max_cost_usd:
            raise BudgetExceeded(f"{calls} invocaciones, {cost} USD")
        return price

    def settle_approval(self, case_id: str, approver: str) -> CaseState:
        """Tras la decisión de un operador: cierra el caso sin necesitar el token del cliente."""
        with self._locks[case_id]:
            case = self.store.get_case(case_id)
            if CaseState(case["state"]) is CaseState.AWAITING_APPROVAL:
                grant = Grant(subject=case["customer_id"], audience=API_AUDIENCE,
                              scopes=frozenset({"aprobacion:registrar"}), actors=(approver, SUPERVISOR),
                              expires_at=0, token_id="")
                with self._case_span(case, "aprobacion"):
                    self._check_approval(case, grant)
            return CaseState(self.store.get_case(case_id)["state"])

    def _run(self, case: dict, grant: Grant) -> None:
        case_id = case["id"]
        if CaseState(case["state"]) is CaseState.AWAITING_APPROVAL:
            return self._check_approval(case, grant)
        claim = ClaimRequest.model_validate_json(case["claim"])

        triage = self._step(case_id, "triage", TriageResult, grant, TRIAGE, {"reclamo:leer"},
                            lambda _: self.triage.run(claim.text))
        self._advance(case_id, CaseState.TRIAGED, category=triage.category)

        context = self._step(case_id, "pedidos", OrderContext, grant, ORDERS,
                             {"pedidos:leer", "reclamos:leer"},
                             lambda t: self.orders.run(t, claim.order_id, case_id),
                             order_id=claim.order_id)
        self._advance(case_id, CaseState.ORDER_FETCHED)

        answer = self._step(case_id, "politica", KnowledgeAnswer, grant, POLICY, {"politicas:leer"},
                            lambda t: self.knowledge.run(t, triage.category))
        self._advance(case_id, CaseState.POLICY_CHECKED)

        risk = self._step(case_id, "riesgo", RiskResult, grant, RISK, {"reclamos:leer"},
                          lambda t: self.risk.run(t, context, claim.text, claim.amount, case_id),
                          order_id=claim.order_id)
        self.store.annotate(case_id, risk=risk.level, flags=",".join(risk.flags))

        saved = self.store.get_step(case_id, "decision")
        if saved is None:
            with self.tracer.start_as_current_span("decision_de_politica"):
                decision = self.policy.decide(triage.category, context, self.today(), claim.amount,
                                              risk=risk.level, citations=answer.citations)
            if not triage.confirmed and decision.outcome is Outcome.AUTO:
                decision = decision.model_copy(update={
                    "outcome": Outcome.APPROVAL, "reasons": ("categoria_sin_confirmar",)})
            self.store.save_step(case_id, "decision", decision.model_dump(mode="json"))
            self.audit.record(case_id, "decision", grant, decision.outcome, {
                "amount": decision.amount, "reasons": decision.reasons, "policy": decision.policy_id,
                "version": decision.policy_version, "citations": [c.doc_id for c in decision.citations]})
        else:
            decision = Decision.model_validate(saved)
        self._advance(case_id, CaseState.DECIDED)

        if decision.outcome is Outcome.DENY:
            self._close(case_id, grant, CaseState.DENIED, decision, decision.reasons[0])
        elif decision.outcome is Outcome.ESCALATE:
            self._close(case_id, grant, CaseState.ESCALATED, decision, decision.reasons[0])
        else:
            self._refund(case_id, grant, claim.order_id, decision, risk.level)

    def _refund(self, case_id: str, grant: Grant, order_id: str, decision: Decision, level: str) -> None:
        key = f"refund:{order_id}"
        previous = self.store.claim_operation(key, case_id, decision.amount)
        if previous is not None:
            return self._resume_operation(case_id, grant, decision, previous)

        try:
            self._ensure_active(case_id)  # después de reservar: ver revoke()
        except CaseRevoked:
            self.store.update_operation(key, "denegado", detail="revocado")
            raise

        token = self._delegate(case_id, grant, REFUND.name, REFUND.audience, {"reembolso:emitir"},
                               allowed=REFUND.max_scopes, order_id=order_id, max_amount=decision.amount)
        acting = self.issuer.verifier.verify(token, REFUND.audience)
        self.audit.record(case_id, "reembolso.solicitado", acting,
                          detail={"amount": decision.amount, "operation_key": key})
        # Si la política pide aprobación, se declara riesgo medio para que el Gateway también la exija.
        risk = "medio" if decision.outcome is Outcome.APPROVAL else level
        try:
            with self.tracer.start_as_current_span("agente.reembolso", attributes={
                    "warrant.case_id": case_id, "warrant.agent": REFUND.name}):
                result = self._call_gateway(case_id, token, order_id, decision.amount, risk, key)
        except (TransientError, BudgetExceeded):
            self.store.update_operation(key, "denegado", detail="no_se_llego_a_ejecutar")
            raise
        except UnknownOutcome:
            self.store.update_operation(key, "desconocido")
            self.audit.record(case_id, "reembolso.resultado", acting, "desconocido")
            raise
        self._apply(case_id, acting, decision, key, result)

    def _call_gateway(self, case_id: str, token: str, order_id: str, amount: Decimal, risk: str,
                      key: str) -> GatewayResult:
        """Solo se reintenta cuando es seguro que no hubo efectos (sin conexión o 429)."""
        for attempt in range(1, self.attempts + 1):
            price = self._spend(case_id, REFUND.name)
            started = time.perf_counter()
            try:
                result = self.refunds.run(token, order_id, amount, risk, key)
                self._log_run(case_id, REFUND.name, "ok", attempt, started, price)
            except TransientError:
                self._log_run(case_id, REFUND.name, "fallo", attempt, started, price)
                if attempt == self.attempts:
                    raise
                self.sleep(2 ** (attempt - 1))
                continue
            if result.status is not GatewayStatus.RATE_LIMITED:
                return result
            if attempt < self.attempts:
                self.sleep(result.retry_after)
        raise TransientError("límite de frecuencia del gateway")

    def _apply(self, case_id: str, acting: Grant, decision: Decision, key: str, result: GatewayResult) -> None:
        stored = {GatewayStatus.EXECUTED: "ejecutado", GatewayStatus.APPROVAL_REQUIRED: "pendiente",
                  GatewayStatus.DENIED: "denegado"}[result.status]
        self.store.update_operation(key, stored, result.approval_id, result.reason)
        self.audit.record(case_id, "reembolso.resultado", acting, stored,
                          {"reason": result.reason, "approval_id": result.approval_id})
        if CaseState(self.store.get_case(case_id)["state"]) is CaseState.REVOKED:
            # Llegó tarde: queda registrado para que una persona actúe (ver docs/runbook.md).
            self.audit.record(case_id, "revocacion.tardia", acting, stored)
            return None
        if result.status is GatewayStatus.EXECUTED:
            self._close(case_id, acting, CaseState.REFUNDED, decision)
        elif result.status is GatewayStatus.DENIED and result.reason.startswith("argument_rule"):
            self._close(case_id, acting, CaseState.DENIED, decision, "rechazado_por_el_gateway")
        elif result.status is GatewayStatus.DENIED:
            # Suspensión, presupuesto o credenciales: no es una decisión sobre el reclamo.
            self._close(case_id, acting, CaseState.ESCALATED, decision, "gateway_no_pudo_ejecutar")
        else:
            self._close(case_id, acting, CaseState.AWAITING_APPROVAL, decision)

    def _resume_operation(self, case_id: str, grant: Grant, decision: Decision, previous: dict) -> None:
        if previous["case_id"] != case_id:
            return self._close(case_id, grant, CaseState.ESCALATED, decision, "otro_caso_sobre_el_pedido")
        status = previous["status"]
        if status == "ejecutado":
            return self._close(case_id, grant, CaseState.REFUNDED, decision)
        if status == "pendiente":
            return self._close(case_id, grant, CaseState.AWAITING_APPROVAL, decision)
        # "enviando" o "desconocido": pudo haberse ejecutado antes de la caída.
        self._escalate(case_id, grant, "resultado_desconocido")

    def _check_approval(self, case: dict, grant: Grant) -> None:
        case_id, key = case["id"], f"refund:{case['order_id']}"
        operation = self.store.get_operation(key)
        decision = Decision.model_validate(self.store.get_step(case_id, "decision"))
        try:
            result = self.gateway.approval(operation["approval_id"])
        except TransientError:
            return  # sigue en espera; se puede volver a consultar
        if result.status is GatewayStatus.PENDING:
            return
        stored = "ejecutado" if result.status is GatewayStatus.EXECUTED else "denegado"
        self.store.update_operation(key, stored, detail=result.reason)
        self.audit.record(case_id, "aprobacion.resuelta", grant, stored,
                          {"approval_id": operation["approval_id"], "reason": result.reason})
        if result.status is GatewayStatus.EXECUTED:
            self._close(case_id, grant, CaseState.REFUNDED, decision)
        elif result.reason == "rejected":
            self._close(case_id, grant, CaseState.DENIED, decision, "aprobacion_rechazada")
        else:  # vencida o revocada: nadie decidió sobre el reclamo
            self._close(case_id, grant, CaseState.ESCALATED, decision, "aprobacion_sin_resolver")

    # --- utilidades ---
    def _delegate(self, case_id: str, parent: Grant, actor: str, audience: str, scopes: set[str],
                  **limits) -> str:
        try:
            token = self.issuer.delegate(parent, actor, audience, scopes, **limits)
        except AuthError:
            self.audit.record(case_id, "delegacion.rechazada", parent, "rechazada",
                              {"actor": actor, "scopes": sorted(scopes)})
            raise
        self.audit.record(case_id, "delegacion.emitida", self.issuer.verifier.verify(token, audience),
                          detail={"audience": audience})
        return token

    def _step(self, case_id: str, name: str, model, grant: Grant, agent: AgentSpec, scopes: set[str],
              run, **limits):
        """Devuelve la salida guardada o ejecuta el agente con un token recién atenuado."""
        self._ensure_active(case_id)
        saved = self.store.get_step(case_id, name)
        if saved is not None:
            return model.model_validate(saved)
        token = self._delegate(case_id, grant, agent.name, agent.audience, scopes,
                               allowed=agent.max_scopes, groups=agent.groups, **limits)
        acting = self.issuer.verifier.verify(token, agent.audience)
        for attempt in range(1, self.attempts + 1):
            price = self._spend(case_id, agent.name)
            started = time.perf_counter()
            try:
                with metered() as used, self.tracer.start_as_current_span(f"agente.{name}", attributes={
                        "warrant.case_id": case_id, "warrant.agent": agent.name,
                        "warrant.subject": grant.subject, "warrant.attempt": attempt}):
                    output = model.model_validate(self._with_timeout(run, token).model_dump())
                price = self._charge(case_id, price, used)
                self._log_run(case_id, agent.name, "ok", attempt, started, price)
                break
            except TransientError:
                self._log_run(case_id, agent.name, "fallo", attempt, started, price)
                if attempt == self.attempts:
                    self.audit.record(case_id, f"agente.{name}", acting, "fallo")
                    raise
                self.sleep(2 ** (attempt - 1))
        self.store.save_step(case_id, name, output.model_dump(mode="json"))
        self.audit.record(case_id, f"agente.{name}", acting)
        return output

    def _charge(self, case_id: str, price, used):
        """Suma el costo real del modelo; la siguiente invocación comprueba el presupuesto."""
        if used.cost_usd:
            self.store.add_cost(case_id, used.cost_usd)
        return price + used.cost_usd

    def _log_run(self, case_id: str, agent: str, result: str, attempt: int, started: float, cost) -> None:
        self.store.record_run(case_id, agent, result, attempt, (time.perf_counter() - started) * 1000, cost)

    def _with_timeout(self, run, token: str):
        """Los pasos que pasan por aquí solo leen: abandonar uno lento no deja efectos a medias."""
        future = self._pool.submit(contextvars.copy_context().run, run, token)
        try:
            return future.result(timeout=self.step_timeout)
        except StepTimeout as exc:
            raise TransientError("tiempo límite excedido") from exc

    def _advance(self, case_id: str, target: CaseState, **fields) -> None:
        current = CaseState(self.store.get_case(case_id)["state"])
        if current in _PROGRESS and _PROGRESS.index(current) < _PROGRESS.index(target):
            self.store.transition(case_id, target, **fields)

    def _close(self, case_id: str, grant: Grant, state: CaseState, decision: Decision | None,
               reason: str = "") -> None:
        saved = self.store.get_step(case_id, "riesgo")
        risk = RiskResult.model_validate(saved) if saved else None
        started = time.perf_counter()
        with metered() as used, self.tracer.start_as_current_span("agente.comunicacion", attributes={
                "warrant.case_id": case_id, "warrant.agent": COMMUNICATION.name}):
            draft: Draft = self.communication.run(
                state, decision.amount if decision else None, self.policy.currency, reason, risk)
        # La respuesta se redacta siempre, también al agotar el presupuesto: solo se contabiliza.
        price = self.budget.price(COMMUNICATION.name)
        self.store.consume(case_id, price)
        price = self._charge(case_id, price, used)
        self._log_run(case_id, COMMUNICATION.name, "ok", 1, started, price)
        status = "borrador" if draft.requires_review else "enviado"
        self.store.transition(case_id, state, message=draft.text, message_status=status)
        self.audit.record(case_id, "caso.estado", grant, state, {"reason": reason} if reason else None)
        self.audit.record(case_id, f"mensaje.{status}", grant)

    def _escalate(self, case_id: str, grant: Grant, reason: str) -> None:
        if CaseState(self.store.get_case(case_id)["state"]) not in TERMINAL_STATES:
            self._close(case_id, grant, CaseState.ESCALATED, None, reason)
