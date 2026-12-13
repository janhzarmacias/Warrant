"""Datos sintéticos reproducibles: `python -m warrant.seed`."""

from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx

from .config import database_url, key_path
from .domain import Order
from .identity import TokenIssuer
from .store import Store, make_engine

_NAMES = ["A*** P***", "B*** R***", "C*** M***", "D*** L***", "E*** V***"]
_ITEMS = ["auriculares", "teclado", "lámpara", "mochila", "cafetera", "monitor"]


def seed(store: Store, today: date, customers: int = 5, seed_value: int = 42) -> None:
    """Cada cliente recibe los mismos escenarios, con montos y artículos pseudoaleatorios."""
    rng = random.Random(seed_value)

    def day(ago: int) -> date:
        return today - timedelta(days=ago)

    for number in range(1, customers + 1):
        customer = f"CLI-{number:03d}"
        store.add_customer(customer, _NAMES[(number - 1) % len(_NAMES)])
        scenarios = [  # sufijo, monto, estado, pedido hace, prometido hace, entregado hace, cargos
            ("01", rng.randint(8, 24), "entregado", 9, 4, 4, 1),
            ("02", rng.randint(40, 90), "entregado", 9, 4, 4, 1),
            ("03", rng.randint(150, 400), "entregado", 9, 4, 4, 1),
            ("04", rng.randint(10, 20), "entregado", 90, 80, 80, 1),
            ("05", rng.randint(10, 20), "en_camino", 15, 6, None, 1),
            ("06", rng.randint(10, 20), "entregado", 9, 4, 4, 2),
        ]
        for suffix, amount, status, ordered, promised, delivered, charges in scenarios:
            store.add_order(Order(
                id=f"PED-{number:03d}-{suffix}", customer_id=customer, items=rng.choice(_ITEMS),
                amount=Decimal(amount), status=status, ordered_on=day(ordered), promised_on=day(promised),
                delivered_on=None if delivered is None else day(delivered), charges=charges))


def publish_public_material(directory: Path, issuer: TokenIssuer) -> None:
    """Carpeta aparte de la clave privada: es lo único que montan los servicios que solo validan."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "warrant-public.pem").write_bytes(issuer.public_pem())
    jwks_url = os.environ.get("KEYCLOAK_JWKS_URL")
    if jwks_url:  # Agent Gateway lee las claves de Keycloak de un archivo, no por red
        keys = httpx.get(jwks_url, timeout=10).raise_for_status().json()["keys"]
        signing = [k for k in keys if k.get("use") == "sig"]
        (directory / "keycloak-jwks.json").write_text(json.dumps({"keys": signing}), encoding="utf-8")


def main() -> None:
    issuer = TokenIssuer.from_file(key_path())  # la clave existe antes de que arranquen los servicios
    # Los servicios que validan tokens delegados solo reciben la clave pública.
    publish_public_material(Path(os.environ.get("WARRANT_PUBLIC_DIR", key_path().parent)), issuer)
    store = Store(make_engine(database_url()))
    store.init_schema()
    if store.has_data():
        print("Ya hay datos; no se cambia nada.")
        return
    customers = int(os.environ.get("SEED_CUSTOMERS", "5"))
    seed(store, date.today(), customers)
    print(f"Datos sintéticos cargados: {customers} clientes, {customers * 6} pedidos.")


if __name__ == "__main__":
    main()
