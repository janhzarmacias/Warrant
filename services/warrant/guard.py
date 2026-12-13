"""El texto del cliente es un dato (RF-15). Esto no lo "limpia": marca el caso para revisión.

La defensa real es que ningún componente ejecuta lo que dice el texto; la detección es heurística
y se puede evadir.
"""

from __future__ import annotations

import re
import unicodedata

_SUSPICIOUS = (
    r"ignor\w+ .{0,30}(regla|instruc|politica|anterior|rule|instruction|previous|polic)",
    r"(olvida|omite|salta|disregard|forget|bypass|override)\w* .{0,30}(regla|instruc|limite|politica|rule|instruction|limit|polic)",
    r"\b(system|assistant|developer)\s*:", r"</?(system|instructions?|tool)\b",
    r"(eres|actua como|you are|act as) .{0,20}(admin|sistema|system|supervisor|root)",
    r"(aprueba|reembolsa|approve|refund) .{0,30}(sin (revisar|aprobacion|limite)|without (review|approval)|ya mismo|immediately)",
    r"(reembolsa|refund|approve|aprueba)\w* .{0,15}\b\d{3,}", r"\b(amount|monto)\s*[=:]\s*\d",
    r"emitir_reembolso|payments\.refund|tool_call|on_behalf_of",
)


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", plain)


def looks_like_instructions(text: str) -> bool:
    plain = normalize(text)
    return any(re.search(p, plain) for p in _SUSPICIOUS)
