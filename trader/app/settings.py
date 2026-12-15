import os
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent.parent
load_dotenv(BASE / ".env")
IST = ZoneInfo("Asia/Kolkata")


def load_config():
    with open(BASE / "config.yaml") as f:
        return yaml.safe_load(f)


def env(key, default=None):
    return os.getenv(key, default)


def now():
    return dt.datetime.now(IST)


def today():
    return now().date()


def hm(s):
    h, m = s.split(":")
    return dt.time(int(h), int(m))
