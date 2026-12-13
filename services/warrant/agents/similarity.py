"""Triage por similitud con ejemplos, con un modelo local de embeddings (sin claves; el texto no sale).

Orden: las reglas deciden si reconocen una causa. Si no, se compara con los ejemplos y solo se
acepta una categoría que gane con claridad; en cualquier otro caso decide una persona.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yaml

from ..domain import Category, TriageResult
from .triage import TriageAgent, rule_matches

E5_MODEL = "intfloat/multilingual-e5-small"
Embed = Callable[[list[str]], list[list[float]]]


def local_embedder() -> Embed:
    """Requiere `pip install -e .[local]`. La primera vez descarga el modelo (unos 450 MB)."""
    import os

    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    if not any(m["model"] == E5_MODEL for m in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(model=E5_MODEL, pooling=PoolingType.MEAN, normalization=True,
                                       sources=ModelSource(hf=E5_MODEL), dim=384, model_file="onnx/model.onnx")
    model = TextEmbedding(model_name=E5_MODEL)
    return lambda texts: [v.tolist() for v in model.embed([f"query: {t}" for t in texts])]


class SimilarTriage(TriageAgent):
    def __init__(self, embed: Embed, examples: Path, neighbours: int = 3, margin: float = 0.01) -> None:
        self.embed, self.neighbours, self.margin = embed, neighbours, margin
        data = yaml.safe_load(examples.read_text(encoding="utf-8"))
        self.examples = {Category(name): embed(texts) for name, texts in data.items()}

    def scores(self, claim_text: str) -> dict[Category, float]:
        """Parecido medio con los `neighbours` ejemplos más cercanos de cada categoría."""
        vector = self.embed([claim_text])[0]
        result = {}
        for category, vectors in self.examples.items():
            near = sorted((sum(a * b for a, b in zip(vector, v, strict=True)) for v in vectors), reverse=True)
            near = near[: self.neighbours]
            result[category] = sum(near) / len(near)
        return result

    def run(self, claim_text: str) -> TriageResult:
        found = rule_matches(claim_text)
        if len(found) > 1:  # dos causas a la vez: decide una persona
            return _result(Category.OTHER)
        scores = self.scores(claim_text)
        ranked = sorted(scores, key=scores.get, reverse=True)
        clear = scores[ranked[0]] - scores[ranked[1]] >= self.margin
        if found:
            # La regla reconoce una causa; se descarta solo si los ejemplos dicen claramente otra cosa.
            if clear and ranked[0] is Category.OTHER:
                return _result(Category.OTHER)
            return _result(found[0], confirmed=clear and ranked[0] is found[0])
        # Sin regla que la respalde, la categoría sale solo del parecido.
        return _result(ranked[0] if clear else Category.OTHER, confirmed=False)


def _result(category: Category, confirmed: bool = True) -> TriageResult:
    return TriageResult(category=category, route="persona" if category is Category.OTHER else "reembolso",
                        confirmed=confirmed)
