import pytest


@pytest.fixture(autouse=True)
def no_usage_counts(monkeypatch):
    """The tests never add to the usage counts of the person who runs them."""
    monkeypatch.setenv("DO_NOT_TRACK", "1")
