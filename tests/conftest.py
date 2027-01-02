import pytest


@pytest.fixture(autouse=True)
def no_brains(monkeypatch):
    """A brain set in .env must never make a test call a model or drive the desktop."""
    from jarvis.agent import Planner
    monkeypatch.setattr(Planner, "brains", [])
