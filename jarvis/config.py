import json
import logging
import logging.handlers
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
SOUNDS = ROOT / "assets" / "sounds"
ENV = ROOT / ".env"
DATA.mkdir(exist_ok=True)
load_dotenv(ENV)


def load(name):
    return yaml.safe_load((CONFIG / f"{name}.yaml").read_text(encoding="utf-8")) or {}


def save(name, value):
    tmp = CONFIG / f"{name}.yaml.tmp"
    tmp.write_text(yaml.safe_dump(value, sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(CONFIG / f"{name}.yaml")


def read_json(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(name, value):
    tmp = DATA / (name + ".tmp")
    tmp.write_text(json.dumps(value), encoding="utf-8")
    tmp.replace(DATA / name)


SECRET = re.compile(r"(sk-[\w-]{8,}|gsk_\w{8,}|AIza[\w-]{20,}|hk-[\w-]{8,}|(?<![\d.])\b\d{6}\b(?!\.\d))")


def redact(text):
    return SECRET.sub("[redacted]", str(text))


class _Redact(logging.Filter):
    def filter(self, record):
        record.msg, record.args = redact(record.getMessage()), ()
        return True


def setup_logging():
    handler = logging.handlers.RotatingFileHandler(DATA / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(_Redact())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
