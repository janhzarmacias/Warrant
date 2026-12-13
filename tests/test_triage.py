"""RF-04: clasificación y ruta."""
import pytest

from warrant.agents.triage import TriageAgent
from warrant.domain import Category

D, L, C, O = Category.DAMAGED, Category.LATE, Category.DUPLICATE, Category.OTHER


@pytest.mark.parametrize("text,category", [
    ("El producto llegó dañado", D), ("Llegó roto", D), ("La taza está rota", D), ("Vino defectuoso", D),
    ("La caja estaba abollada", D), ("It arrived damaged", D), ("The screen is broken", D),
    ("El pedido llegó tarde", L), ("Hubo un retraso enorme", L), ("Mucha demora", L),
    ("Mi paquete no ha llegado", L), ("The delivery was late", L), ("It never arrived", L),
    ("Me cobraron dos veces... cobro duplicado", C), ("Me hicieron un doble cargo", C),
    ("Veo dos cobros en mi tarjeta", C), ("I was charged twice", C),
    ("Quiero hablar con alguien", O), ("Hola", O), ("Llegó tarde y además roto", O),
])
def test_classification(text, category):
    result = TriageAgent().run(text)
    assert result.category is category
    assert result.route == ("persona" if category is O else "reembolso")
