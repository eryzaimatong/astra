"""Scale behaviour found in the staging load drill."""
from astra import db as dbm
from conftest import create_event, event_slug, login, make_app, register


def test_ip_limit_is_generous_by_default_and_configurable(tmp_path, frozen_window):
    app = make_app(tmp_path)
    assert app.config["REG_IP_LIMIT"][0] >= 1000  # a whole campus can share one carrier/venue IP
    small = make_app(tmp_path / "s", REG_IP_LIMIT=(3, 600))
    c = small.test_client()
    login(c)
    slug = event_slug(small, create_event(c))
    codes = [register(small.test_client(), slug, email=f"ip{i}@example.com").status_code for i in range(5)]
    assert codes[:3] == [303, 303, 303] and codes[3:] == [429, 429]


def test_schema_version_is_recorded_so_cold_starts_skip_ddl(tmp_path):
    app = make_app(tmp_path)
    conn = dbm.connect(app.config["DATABASE"])
    try:
        assert dbm.schema_is_current(conn)
    finally:
        conn.close()


def test_responses_report_server_processing_time(client):
    h = client.get("/healthz").headers.get("Server-Timing", "")
    assert h.startswith("app;dur=")
