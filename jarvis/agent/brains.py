"""The models that drive the planner loop: a quick one for short tasks, a long one for the rest.
Any OpenAI-compatible endpoint with tool calls. Both are blank until set in .env."""
import os

import requests


class Brain:
    def __init__(self, url, model, key=""):
        self.url, self.model, self.key = url.rstrip("/"), model, key
        self.blind = False          # set when the endpoint refuses pictures

    def complete(self, messages, tools, max_tokens=1500, timeout=60):
        """(message, finish_reason). The key never appears in an error."""
        if self.blind:
            messages = without_images(messages)
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        reply = requests.post(f"{self.url}/chat/completions", headers=headers, timeout=timeout,
                              json={"model": self.model, "messages": messages, "tools": tools, "temperature": 0, "max_tokens": max_tokens})
        if reply.status_code == 400 and not self.blind and "image" in reply.text.lower():
            self.blind = True
            return self.complete(messages, tools, max_tokens, timeout)
        if not reply.ok:
            raise RuntimeError(f"HTTP {reply.status_code}: {reply.text[:200]}")
        choice = reply.json()["choices"][0]
        return choice["message"], choice.get("finish_reason") or ""


def without_images(messages):
    return [{**m, "content": [p for p in m["content"] if p.get("type") != "image_url"]} if isinstance(m.get("content"), list) else m
            for m in messages]


def from_env(env=os.environ):
    """[quick, long], or [] when nothing is set. One configured brain does both jobs."""
    found = []
    for kind in ("QUICK", "LONG"):
        url, model = env.get(f"{kind}_BRAIN_URL", "").strip(), env.get(f"{kind}_BRAIN_MODEL", "").strip()
        if url.startswith(("http://", "https://")) and model:
            found.append(Brain(url, model, env.get(f"{kind}_BRAIN_KEY", "").strip()))
    return found * 2 if len(found) == 1 else found
