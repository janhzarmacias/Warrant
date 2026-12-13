from __future__ import annotations

from ..domain import Category, KnowledgeAnswer
from ..integrations.knowledge import KnowledgeBase


class PolicyAgent:
    """Busca las reglas aplicables. Si no hay cita, no inventa ninguna."""

    def __init__(self, knowledge: KnowledgeBase) -> None:
        self.knowledge = knowledge

    def run(self, token: str, category: Category) -> KnowledgeAnswer:
        if category is Category.OTHER:
            return KnowledgeAnswer(abstained=True)
        return self.knowledge.ask(token, category)
