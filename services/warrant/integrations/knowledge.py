"""Conocimiento de políticas: Clearance por MCP, o un sustituto local que filtra por rol."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import yaml

from ..domain import Category, Citation, KnowledgeAnswer
from .mcp_client import call_tool

_QUESTIONS = {
    Category.DAMAGED: "¿Qué reglas aplican al reembolso de un producto dañado?",
    Category.LATE: "¿Qué reglas aplican al reembolso por entrega tardía?",
    Category.DUPLICATE: "¿Qué reglas aplican al reembolso de un cobro duplicado?",
}


class KnowledgeBase(Protocol):
    def ask(self, token: str, category: Category) -> KnowledgeAnswer: ...


class LocalKnowledge:
    """Sustituto para pruebas y demo sin Clearance. No es un control de seguridad equivalente."""

    def __init__(self, directory: Path, role: str = "soporte") -> None:
        self.role = role
        self.documents = []
        for path in sorted(directory.glob("*.md")):
            _, header, body = path.read_text(encoding="utf-8").split("---", 2)
            self.documents.append((yaml.safe_load(header), body.strip()))

    def ask(self, token: str, category: Category) -> KnowledgeAnswer:
        found = [(m, b) for m, b in self.documents
                 if self.role in m["allowed_roles"] and category.value in m.get("topics", [])]
        if not found:
            return KnowledgeAnswer(abstained=True)
        return KnowledgeAnswer(
            abstained=False, answer=found[0][1],
            citations=tuple(Citation(doc_id=m["id"], title=m["title"]) for m, _ in found))


class ClearanceKnowledge:
    """Herramienta `ask` de Clearance (docs/mcp.md).

    0.1: usa un token de Clearance de un usuario de soporte (`CLEARANCE_TOKEN`); el token delegado
    de Warrant todavía no es aceptado allí. Se corrige en 0.2 con intercambio de tokens.
    """

    def __init__(self, url: str, clearance_token: str, caller=call_tool) -> None:
        self.url = url
        self._token = clearance_token
        self._call = caller

    def ask(self, token: str, category: Category) -> KnowledgeAnswer:
        reply = self._call(self.url, self._token, "ask", {"question": _QUESTIONS[category]})
        citations = tuple(
            Citation(doc_id=c["doc_id"], title=c["title"], section=c.get("section") or "")
            for c in reply.get("citations", []))
        abstained = bool(reply.get("abstained", True)) or not citations
        return KnowledgeAnswer(abstained=abstained, answer=reply.get("answer", ""),
                               citations=() if abstained else citations)
