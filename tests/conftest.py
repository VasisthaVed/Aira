import pytest
from unittest.mock import Mock
import tempfile
import os
from pathlib import Path
from aria.profile_store import ProfileStore

@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    """ProfileStore backed by a temp directory — no ~/.aria pollution."""
    monkeypatch.setattr("aria.profile_store.ARIA_DIR", tmp_path)
    monkeypatch.setattr("aria.profile_store.DB_PATH", tmp_path / "profile.db")
    store = ProfileStore()
    yield store
    store.close()

@pytest.fixture
def mock_connector():
    conn = Mock()
    conn.send.return_value = ("mock response text", {"tokens": 10})
    conn.send_stream.return_value = iter(["mock ", "response"])
    return conn
