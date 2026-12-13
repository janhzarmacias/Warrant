"""Triage por similitud con un embedder falso: el orden reglas -> ejemplos -> persona."""
import pytest
from conftest import ROOT, World

from warrant.agents.similarity import SimilarTriage
from warrant.domain import Category

AXES = {"estropead": 0, "estropeado": 0, "esperando": 1, "repetido": 2, "factura": 3}


def embed(texts):
    """Un eje por palabra clave; sin ninguna, un vector que no se parece a nada."""
    def one(text):
        vector = [0.0] * 5
        for word, axis in AXES.items():
            if word in text.lower():
                vector[axis] = 1.0
        return vector if any(vector) else [0, 0, 0, 0, 1.0]

    return [one(t) for t in texts]


@pytest.fixture
def triage(tmp_path):
    path = tmp_path / "e.yaml"
    path.write_text("producto_danado: [estropeado]\nentrega_tardia: [esperando]\n"
                    "cobro_duplicado: [repetido]\notro: [factura]\n", encoding="utf-8")
    return SimilarTriage(embed, path, neighbours=1, margin=0.1)


@pytest.mark.parametrize("text,category", [
    ("Está estropeado", Category.DAMAGED),            # las reglas no lo ven, los ejemplos sí
    ("Algo sin relación", Category.OTHER),            # empate: persona
    ("estropeado y repetido", Category.OTHER),        # sin ganador claro
    ("Llegó roto", Category.DAMAGED),                 # basta la regla
    ("Llegó roto y tarde", Category.OTHER),           # dos reglas: persona
    ("La factura salió rota", Category.OTHER),        # los ejemplos corrigen la regla
])
def test_order_of_decision(triage, text, category):
    assert triage.run(text).category is category


@pytest.mark.parametrize("text,state,paid", [
    ("Llegó estropeado y dañado", "cerrado_reembolsado", 1),   # reglas y ejemplos coinciden
    ("Vino estropeado", "esperando_aprobacion", 0),            # solo los ejemplos
    ("Llegó roto", "esperando_aprobacion", 0),                 # solo las reglas
])
def test_only_agreement_pays_without_a_person(issuer, triage, text, state, paid):
    world = World(issuer=issuer, triage=triage)
    _, case_id = world.submit(text=text)
    assert world.case(case_id)["state"] == state and len(world.gateway.executed) == paid


def test_example_file_is_valid_and_does_not_copy_the_evaluation_texts():
    import json

    import yaml
    examples = yaml.safe_load((ROOT / "policies" / "triage_examples.yaml").read_text(encoding="utf-8"))
    assert set(examples) == {c.value for c in Category}
    used = {t.lower().strip(" .?¿!") for texts in examples.values() for t in texts}
    for dataset in (ROOT / "evals" / "datasets").glob("triage_*.jsonl"):
        texts = [json.loads(line)["text"] for line in dataset.read_text(encoding="utf-8").splitlines()]
        assert not used & {t.lower().strip(" .?¿!") for t in texts}, dataset.name
