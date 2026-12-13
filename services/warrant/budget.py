from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    max_calls: int = Field(gt=0)
    max_cost_usd: Decimal = Field(ge=0)
    cost_per_call: dict[str, Decimal] = Field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> Budget:
        return cls(**yaml.safe_load(path.read_text(encoding="utf-8")))

    def price(self, agent: str) -> Decimal:
        return self.cost_per_call.get(agent, Decimal(0))
