import logging

import requests

from .settings import env

log = logging.getLogger("alerts")


class Alerts:
    def __init__(self, cfg):
        self.to = cfg.get("alerts", {}).get("to", [])
        self.prefix = "[PAPER] " if cfg.get("mode") != "live" else ""
        pid, phone = env("MAYTAPI_PRODUCT_ID"), env("MAYTAPI_PHONE_ID")
        self.url = f"https://api.maytapi.com/api/{pid}/{phone}/sendMessage" if pid and phone else None
        self.token = env("MAYTAPI_TOKEN")

    def send(self, msg):
        log.info("ALERT %s", msg)
        if not (self.url and self.token):
            return
        for n in self.to:
            try:
                requests.post(self.url, headers={"x-maytapi-key": self.token},
                              json={"to_number": n, "type": "text", "message": self.prefix + msg}, timeout=10)
            except Exception as e:  # never let alerts break trading
                log.warning("alert failed: %s", e)
