import logging

import uvicorn

from app.alerts import Alerts
from app.db import DB
from app.engine import Engine
from app.settings import BASE, load_config
from app.web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    handlers=[logging.FileHandler(BASE / "trader.log"), logging.StreamHandler()])

cfg = load_config()
engine = Engine(cfg, DB(str(BASE / "trader.db")), Alerts(cfg))
app = create_app(engine)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=cfg["port"])
