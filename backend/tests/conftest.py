import pytest


@pytest.fixture(autouse=True)
def _silence_anyio(monkeypatch):
    yield
