"""Clasificación por reglas (sin modelo en 0.1, ver ADR 003). No tiene herramientas.

El texto del cliente solo se compara con patrones: nada de lo que diga se ejecuta.
"""

from __future__ import annotations

import re
import unicodedata

from ..domain import Category, TriageResult

_PATTERNS = {
    Category.DUPLICATE: (r"cobr\w* (dos veces|doble)", r"(doble|duplicad\w+) (cobro|cargo)",
                         r"(cobro|cargo)\w* duplicad", r"dos (cobros|cargos)", r"charged twice",
                         r"(double|duplicate) charge"),
    Category.DAMAGED: (r"danad[oa]", r"\brot[oa]s?\b", r"defectuos", r"quebrad", r"abollad",
                       r"damaged", r"broken", r"defective"),
    Category.LATE: (r"\btarde\b", r"\btardio", r"\btardanza", r"\bretras", r"\bdemor",
                    r"no (ha )?llega\w*", r"\blate\b", r"delay", r"never arrived", r"not arrived"),
}


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class TriageAgent:
    def run(self, claim_text: str) -> TriageResult:
        text = _normalize(claim_text)
        matches = [c for c, patterns in _PATTERNS.items() if any(re.search(p, text) for p in patterns)]
        # Sin señal clara o con varias a la vez: decide una persona.
        category = matches[0] if len(matches) == 1 else Category.OTHER
        return TriageResult(category=category, route="persona" if category is Category.OTHER else "reembolso")
