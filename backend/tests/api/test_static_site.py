"""静态站点托管：动态路由模板映射与路径安全。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.infra.static_site import mount_static_site


def _make_client(tmp_path):
    (tmp_path / "index.html").write_text("<h1>home</h1>", encoding="utf-8")
    (tmp_path / "404.html").write_text("<h1>missing</h1>", encoding="utf-8")
    (tmp_path / "runs" / "local").mkdir(parents=True)
    (tmp_path / "runs" / "local.html").write_text("<h1>run entry</h1>", encoding="utf-8")
    (tmp_path / "runs" / "local" / "world.html").write_text("<h1>world</h1>", encoding="utf-8")

    app = FastAPI()
    mount_static_site(app, tmp_path)
    return TestClient(app, raise_server_exceptions=False)


def test_serves_index_at_root(tmp_path):
    resp = _make_client(tmp_path).get("/")
    assert resp.status_code == 200
    assert "home" in resp.text


def test_dynamic_route_maps_to_local_template(tmp_path):
    client = _make_client(tmp_path)
    resp = client.get("/runs/run-123/world")
    assert resp.status_code == 200
    assert "world" in resp.text
    resp = client.get("/runs/run-123")
    assert resp.status_code == 200
    assert "run entry" in resp.text


def test_path_traversal_rejected(tmp_path):
    resp = _make_client(tmp_path).get("/%2e%2e/secret.txt")
    assert resp.status_code == 404


def test_missing_page_falls_back_to_404_html(tmp_path):
    resp = _make_client(tmp_path).get("/nowhere/xyz")
    assert resp.status_code == 404
    assert "missing" in resp.text
