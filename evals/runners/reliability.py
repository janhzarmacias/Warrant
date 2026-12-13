"""Suite de fiabilidad: `python -m evals.runners.reliability`. Umbral: 100 % sin duplicados."""
import tempfile
import threading
from pathlib import Path

from warrant.domain import ClaimRequest, GatewayResult, GatewayStatus, KnowledgeAnswer
from warrant.errors import TransientError, UnknownOutcome
from warrant.integrations.gateway import SimulatedGateway

from .common import report, token, world


class Crash(BaseException):
    pass


class Gateway(SimulatedGateway):
    def __init__(self, failures=(), crash_after=False):
        super().__init__()
        self.failures, self.crash_after = list(failures), crash_after

    def refund(self, **call):
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, BaseException):
                raise failure
            return failure
        result = super().refund(**call)
        if self.crash_after:
            self.crash_after = False
            raise Crash
        return result


LIMITED = GatewayResult(status=GatewayStatus.RATE_LIMITED, retry_after=1)
CLAIM = ClaimRequest(order_id="PED-001-01", text="Llegó roto")


def fail_step(sup, step, failures):
    """Hace que un paso de lectura falle las primeras veces."""
    agent = {"triage": sup.triage, "pedidos": sup.orders, "politica": sup.knowledge, "riesgo": sup.risk}[step]
    real, left = agent.run, list(failures)

    def run(*args):
        if left:
            raise left.pop(0)
        return real(*args)

    agent.run = run


def restart_after_crash(url, gateway, step=None):
    first = world(url, gateway)
    if step:
        fail_step(first, step, [Crash()])
    bearer = token()
    case_id = first.open_case(bearer, CLAIM)
    try:
        first.process(bearer, case_id)
    except Crash:
        pass
    second = world(url, gateway, fresh=False)
    return second, str(second.process(bearer, case_id)), case_id


def scenarios(tmp):
    n = iter(range(100))
    url = lambda: f"sqlite:///{Path(tmp, f'{next(n)}.db').as_posix()}"  # noqa: E731

    for step in ("triage", "pedidos", "politica", "riesgo"):  # 4: caída antes de cada paso
        gateway = Gateway()
        _, state, _ = restart_after_crash(url(), gateway, step)
        yield f"caida-en-{step}", state == "cerrado_reembolsado" and len(gateway.executed) == 1, state

    for name, gateway in [("caida-tras-pagar", Gateway(crash_after=True)),
                          ("caida-antes-de-pagar", Gateway([Crash()]))]:
        _, state, _ = restart_after_crash(url(), gateway)
        yield name, state == "escalado" and len(gateway.executed) <= 1, state

    for step in ("triage", "pedidos", "politica", "riesgo"):  # 4: un fallo pasajero se reintenta
        sup = world()
        fail_step(sup, step, [TransientError()])
        case_id = sup.submit(token(), CLAIM)
        state = sup.store.get_case(case_id)["state"]
        yield f"reintento-{step}", state == "cerrado_reembolsado" and len(sup.gateway.executed) == 1, state

    for name, failures, expected, paid in [
            ("paso-caido", None, "escalado", 0),
            ("gateway-inaccesible", [TransientError()] * 3, "escalado", 0),
            ("gateway-reintento", [TransientError()], "cerrado_reembolsado", 1),
            ("gateway-429", [LIMITED], "cerrado_reembolsado", 1),
            ("gateway-429-persistente", [LIMITED] * 3, "escalado", 0),
            ("gateway-sin-respuesta", [UnknownOutcome()], "escalado", 0)]:
        sup = world(gateway=Gateway(failures or ()))
        if failures is None:
            fail_step(sup, "pedidos", [TransientError()] * 3)
        state = sup.store.get_case(sup.submit(token(), CLAIM))["state"]
        yield name, state == expected and len(sup.gateway.executed) == paid, state

    sup = world()
    bearer = token()
    case_id = sup.submit(bearer, CLAIM)
    for _ in range(5):
        sup.process(bearer, case_id)
    yield "reanudar-cerrado", len(sup.gateway.executed) == 1, f"{len(sup.gateway.executed)} pagos"

    gateway, shared = Gateway(), url()
    sup = world(shared, gateway)
    case_id = sup.submit(bearer, ClaimRequest(order_id="PED-001-02", text="roto"))
    after = world(shared, gateway, fresh=False)
    approval = next(iter(gateway.approvals))
    gateway.decide(approval, True, "op")
    states = [str(after.settle_approval(case_id, "op")) for _ in range(3)]
    yield "reinicio-con-aprobacion", set(states) == {"cerrado_reembolsado"} and len(gateway.executed) == 1, states

    gateway = Gateway()
    sup = world(url(), gateway)
    threads = [threading.Thread(target=sup.submit, args=(token(), CLAIM)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # Un solo intento de pago. Según quién llegue primero, Riesgo ve muchos reclamos y pide aprobación.
    attempts = len(gateway.executed) + len(gateway.approvals)
    yield "reclamos-concurrentes", attempts == 1 and sup.audit.verify()[0], f"{attempts} intentos de pago"

    sup = world(gateway=Gateway())
    sup.knowledge.run = lambda *_: KnowledgeAnswer(abstained=True)
    state = sup.store.get_case(sup.submit(token(), CLAIM))["state"]
    yield "sin-regla", state == "escalado" and not sup.gateway.executed, state


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        results = list(scenarios(tmp))
    report("Fiabilidad", results)


if __name__ == "__main__":
    main()
