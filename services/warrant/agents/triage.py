"""Clasificación por reglas, sin modelo. No tiene herramientas.

El texto del cliente solo se compara con patrones: nada de lo que diga se ejecuta. Ante la duda,
"otro": clasificar de más manda a reembolso algo que debía ver una persona.
"""

from __future__ import annotations

import re
import unicodedata

from ..domain import Category, TriageResult

# Todo sin acentos ni mayúsculas (ver _normalize). `(?:\w+ ){0,n}` admite palabras intermedias.
_DAMAGE = (
    # estado del producto
    r"danad[oa]", r"\br+ot[oa]s?\b", r"\brompi\w+", r"defectu?os", r"\bdefecto", r"quebrad", r"abollad",
    r"aplastad", r"rayad", r"rasgad", r"golpead", r"astillad", r"doblad[oa]\b", r"descosid|descosio",
    r"despegad|despego", r"manchad", r"quemad[oa]", r"\bgrieta", r"agrietad", r"fisur", r"\btrizad",
    r"anicos", r"en pedazos",
    # no funciona
    r"\bno (?:\w+ ){0,2}(?:enciende|prende|funciona|carga|suena|sirve|arranca|responde|cierra|abre)\b",
    r"dej\w+ de (?:funcionar|encender|prender|cargar|sonar)", r"\b(?:gotea|se sale el agua|bota agua|fuga)\b",
    # incompleto o distinto
    r"\b(?:falta|faltan|faltaba)\b.{0,25}\b(?:pieza|parte|pata|tapa|cable|boton|tornillo|accesorio|control|cargador)",
    r"incomplet[oa]",
    # inglés
    r"damaged", r"broken", r"defective", r"cracked", r"smashed", r"shattered", r"\bdented", r"scratched",
    r"\btorn\b", r"leaking", r"\bmissing (?:a |one |some )?(?:part|piece)",
    r"(?:doesn'?t|does not|don'?t|do not|won'?t|will not|stopped) (?:\w+ )?(?:work\w*|turn on|charg\w*)",
)
_LATE = (
    r"\btarde\b", r"\btardio", r"\btardanza", r"\btard(?:o|aron|ando)\b", r"\bretras", r"\batra[sz][ao]",
    r"\bdemor", r"\bno (?:me )?(?:ha |han )?llega\w*", r"\bnunca (?:me )?(?:llego|aparecio|vino|entregaron)",
    r"(?:sigo|aun|todavia) (?:\w+ )?esperando", r"todavia (?:nada|no)\b", r"aun (?:nada|no)\b",
    r"sigue en camino", r"donde (?:esta|quedo|anda) mi (?:paquete|pedido|envio|compra)",
    r"despues de (?:la fecha|lo prometido|lo acordado)", r"fecha (?:prometida|estimada|acordada)",
    r"deb(?:ia|io) (?:estar|llegar|haber llegado)",
    r"\blate\b", r"delay", r"never (?:arrived|came|showed)", r"(?:not|hasn'?t) (?:\w+ )?arrived",
    r"still waiting", r"(?:past|after) the (?:promised|estimated|due)", r"supposed to (?:be here|arrive)",
)
_DUPLICATE = (
    r"(?:cobr|descont|carg|debit|factur|pag)\w*.{0,45}\b(?:dos veces|2 veces|2x|doble(?:mente)?)\b",
    r"\b(?:dos veces|2 veces)\b.{0,30}(?:cobr|descont|carg|debit|pag)\w*",
    r"(?:doble|duplicad\w+) (?:cobro|cargo|debito|pago)", r"(?:cobro|cargo|debito|pago)\w* (?:duplicad|repetid|doble)",
    r"(?:dos|2) (?:cobros|cargos|debitos|transacciones|pagos)", r"cobr\w+ doble",
    r"volvieron a (?:cobrar|descontar|debitar)", r"(?:cobr|descont)\w+ (?:de nuevo|otra vez)",
    r"(?:charged|billed)\b.{0,30}\b(?:twice|two times|2x|again)", r"(?:double|duplicate) (?:charge|billing|payment)",
    r"(?:two|2) (?:charges|payments|transactions)",
)
_PATTERNS = {Category.DUPLICATE: _DUPLICATE, Category.DAMAGED: _DAMAGE, Category.LATE: _LATE}

# "No está roto", "sin ningún daño": se retira antes de buscar. No toca "no enciende" ni "no llegó".
_NEGATED = (
    r"\b(?:no (?:esta|estaba|llego|vino|tiene|presenta)|sin|not|no) (?:\w+ )?"
    r"(?:r+ot[oa]s?|danad\w+|danos?|defect\w+|golpead\w+|rayad\w+|broken|damaged|damage)\b"
)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"(\w)\1{2,}", r"\1\1", plain)  # "rrrroto" -> "rroto"


def rule_matches(claim_text: str) -> list[Category]:
    """Causas que las reglas reconocen en el texto (ninguna, una o varias)."""
    text = re.sub(_NEGATED, " ", _normalize(claim_text))
    return [c for c, patterns in _PATTERNS.items() if any(re.search(p, text) for p in patterns)]


class TriageAgent:
    def run(self, claim_text: str) -> TriageResult:
        matches = rule_matches(claim_text)
        # Sin señal clara o con varias a la vez: decide una persona.
        category = matches[0] if len(matches) == 1 else Category.OTHER
        return TriageResult(category=category, route="persona" if category is Category.OTHER else "reembolso")
