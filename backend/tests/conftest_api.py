"""API fixtures, imported into conftest.py so every test module sees them."""
from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from app.core import settings as settings_module
from app.main import create_app
from app.services import job_store as job_store_module


@pytest.fixture
def api_settings(tmp_path):
    """Point KU_* settings at an isolated tmp storage root for one test.

    The module-level singleton is mutated in place (and restored) because the
    JobRunner, the request handlers and job_service all read it through
    ``get_settings``; patching one import site would leave the others stale.
    """
    original = dataclasses.replace(settings_module.settings)
    live = settings_module.settings
    live.storage_dir = tmp_path / "storage"
    live.max_upload_mb = 5
    live.job_retention_hours = 24
    live.worker_threads = 2
    live.cleanup_interval_seconds = 0      # no background timer during tests
    live.preview_max_page_size = 200
    live.warnings_max_page_size = 500
    live.rule_mode = None                  # follow business_rules.json
    try:
        yield live
    finally:
        for field in dataclasses.fields(original):
            setattr(live, field.name, getattr(original, field.name))


@pytest.fixture
def job_store(api_settings):
    """A fresh in-process store per test, so jobs never leak between tests."""
    original = job_store_module.get_job_store()
    store = job_store_module.InMemoryJobStore()
    job_store_module.set_job_store(store)
    try:
        yield store
    finally:
        job_store_module.set_job_store(original)


@pytest.fixture
def client(api_settings, job_store):
    """TestClient with the app's lifespan run, so the JobRunner is live."""
    app = create_app(api_settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def clean_client(api_settings, job_store):
    """A client whose runs use the 'clean' rule mode via KU_RULE_MODE."""
    api_settings.rule_mode = "clean"
    app = create_app(api_settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_client(api_settings, job_store):
    """Build a TestClient with KU_* settings overridden for one test.

        def test_x(make_client):
            client = make_client(auth_enabled=True, auth_secret="s3cret")

    The app is created AFTER the overrides are applied, which matters: auth and
    SPA serving are wired at create_app time, not per request. ``api_settings``
    restores every field afterwards, so nothing leaks into the next test.
    """
    created = []

    def build(**overrides):
        for name, value in overrides.items():
            assert hasattr(api_settings, name), f"unknown setting {name!r}"
            setattr(api_settings, name, value)
        client = TestClient(create_app(api_settings))
        client.__enter__()
        created.append(client)
        return client

    try:
        yield build
    finally:
        for client in created:
            client.__exit__(None, None, None)
