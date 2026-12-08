import pytest


@pytest.fixture
def fake_dist(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setenv("CONSOLE_DIST", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("path", ["/console/", "/console/runs", "/console/runs/run_abc123"])
def test_console_and_deep_links_return_html_without_token(client, fake_dist, path):
    r = client.get(path, headers={"Authorization": ""})
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "<div id=root>" in r.text


def test_console_redirects_to_trailing_slash(client, fake_dist):
    r = client.get("/console", follow_redirects=False)
    assert r.status_code in (301, 302, 307) and r.headers["location"] == "/console/"


def test_console_serves_assets(client, fake_dist):
    r = client.get("/console/assets/app.js")
    assert r.status_code == 200 and "console.log" in r.text


def test_console_blocks_path_traversal(client, fake_dist):
    r = client.get("/console/../../etc/passwd")
    assert "root:" not in r.text


def test_console_not_built_message(client, tmp_path, monkeypatch):
    monkeypatch.setenv("CONSOLE_DIST", str(tmp_path / "missing"))
    r = client.get("/console/")
    assert r.status_code == 200 and "not built" in r.text


def test_api_routes_unaffected(client):
    assert client.get("/workflows").status_code == 200
