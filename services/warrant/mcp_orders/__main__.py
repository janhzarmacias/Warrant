import os

import uvicorn

from ..config import database_url, key_path
from ..identity import TokenIssuer
from ..store import Store, make_engine
from .server import create_app
from .service import OrderService

store = Store(make_engine(database_url()))
store.init_schema()
verifier = TokenIssuer.from_file(key_path()).verifier
uvicorn.run(create_app(OrderService(store, verifier)), host=os.environ.get("HOST", "127.0.0.1"), port=9001)
