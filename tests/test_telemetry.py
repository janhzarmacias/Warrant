"""RNF-10 (una traza por caso con todos los agentes) y RNF-14 (sin texto ni tokens)."""
from conftest import World
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


def traced(issuer):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return World(issuer=issuer, tracer_provider=provider), exporter


def test_one_trace_per_case_including_approval(issuer):
    world, exporter = traced(issuer)
    _, case_id = world.submit("PED-001-02")
    approval = world.store.get_operation("refund:PED-001-02")["approval_id"]
    world.gateway.decide(approval, True, "op")
    world.supervisor.settle_approval(case_id, "op")
    spans = exporter.get_finished_spans()
    assert len({s.context.trace_id for s in spans}) == 1
    assert {"caso", "supervisor", "aprobacion", "agente.triage", "agente.pedidos", "agente.politica",
            "agente.riesgo", "decision_de_politica", "agente.reembolso", "agente.comunicacion"} <= {
        s.name for s in spans}


def test_spans_carry_no_text_or_tokens(issuer):
    world, exporter = traced(issuer)
    world.submit(text="Roto, mi clave es SECRETO-1")
    dump = " ".join(str(dict(s.attributes)) for s in exporter.get_finished_spans())
    assert "SECRETO" not in dump and "eyJ" not in dump
