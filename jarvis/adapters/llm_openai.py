"""Any OpenAI-compatible chat endpoint; used for both planner and vision."""
import os
import re

import requests


class LLM:
    def __init__(self, cfg):
        self.cfg = cfg
        self.key = os.environ.get(cfg["key_env"])
        if not self.key:
            raise RuntimeError(f"{cfg['key_env']} is not set")

    def complete(self, messages, timeout=20):
        r = requests.post(self.cfg["base_url"].rstrip("/") + "/chat/completions", timeout=timeout,
                          headers={"Authorization": f"Bearer {self.key}"},
                          json={"model": self.cfg["model"], "messages": messages, "temperature": 0, **self.cfg.get("extra", {})})
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        # A router such as FreeLLMAPI may pick a model that thinks out loud or answers with nothing.
        text = re.sub(r"(?s)^\s*<think>.*?</think>", "", r.json()["choices"][0]["message"]["content"] or "").strip()
        if not text:
            raise RuntimeError("empty reply")
        return text


def create(cfg):
    return LLM(cfg)
