"""scripts/publish_plugs.py — uploads plug versions to the plug registry."""

from __future__ import annotations

import base64
import email.parser
import email.policy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_module():
    path = REPO_ROOT / "scripts" / "publish_plugs.py"
    spec = importlib.util.spec_from_file_location("publish_plugs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pp = _load_module()


def _parse_form(request) -> dict:
    """Decode a multipart request body into {name: str | (filename, bytes)}."""
    raw = (
        f"Content-Type: {request.get_header('Content-type')}\r\n\r\n".encode()
        + request.data
    )
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(raw)
    form = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True)
        form[name] = (filename, payload) if filename else payload.decode()
    return form


def test_metadata_comes_from_the_real_plug():
    meta = pp.plug_metadata(REPO_ROOT / "plugs" / "redis" / "redis.py")
    assert meta["name"] == "redis"
    assert meta["type"] == "ASSET"
    assert meta["version"]
    assert meta["commands"] == sorted(meta["commands"])


def test_build_request_sends_every_field_and_the_file():
    path = REPO_ROOT / "plugs" / "laravel" / "laravel.py"
    meta = pp.plug_metadata(path)
    request = pp.build_request(
        "https://registry.test/", "fpc_id", "fps_secret", path, meta
    )

    assert request.full_url == "https://registry.test/api/v1/plugs/laravel/versions"
    assert request.get_method() == "POST"
    token = request.get_header("Authorization").removeprefix("Basic ")
    assert base64.b64decode(token).decode() == "fpc_id:fps_secret"

    form = _parse_form(request)
    content = path.read_bytes()
    assert form["version"] == meta["version"]
    assert form["type"] == "APP"
    assert form["description"] == meta["description"]
    assert json.loads(form["commands"]) == meta["commands"]
    assert form["sha256"] == hashlib.sha256(content).hexdigest()
    assert form["file"] == ("laravel.py", content)


@pytest.fixture
def registry_env(monkeypatch):
    monkeypatch.setenv("FIN_REGISTRY_URL", "https://registry.test")
    monkeypatch.setenv("FIN_REGISTRY_CLIENT_ID", "fpc_id")
    monkeypatch.setenv("FIN_REGISTRY_CLIENT_SECRET", "fps_secret")


def test_main_sends_each_plugs_readme_and_manifest(registry_env, monkeypatch):
    sent = {}

    def fake_publish(request):
        sent[request.full_url.split("/plugs/")[1].split("/")[0]] = _parse_form(request)
        return 201, {}

    monkeypatch.setattr(pp, "publish", fake_publish)
    assert pp.main(["redis"]) == 0
    form = sent["redis"]
    readme = (REPO_ROOT / "plugs" / "redis" / "README.md").read_bytes()
    assert form["docs"] == ("README.md", readme)
    filename, manifest = form["manifest"]
    assert filename == "manifest.json"
    assert json.loads(manifest)["name"] == "redis"
    assert json.loads(manifest)["version"] == form["version"]


def test_build_request_without_docs_sends_only_the_file():
    path = REPO_ROOT / "plugs" / "redis" / "redis.py"
    form = _parse_form(
        pp.build_request("https://r.test", "i", "s", path, pp.plug_metadata(path))
    )
    assert "docs" not in form and "manifest" not in form


def test_plug_docs_refuses_a_missing_or_invalid_readme(tmp_path):
    plug = tmp_path / "demo" / "demo.py"
    plug.parent.mkdir()
    plug.write_text("x = 1\n")
    with pytest.raises(SystemExit, match="README.md is missing"):
        pp.plug_docs(plug)
    (plug.parent / "README.md").write_text("## No frontmatter\n")
    with pytest.raises(SystemExit, match="frontmatter"):
        pp.plug_docs(plug)


@pytest.mark.parametrize(
    "readme, problem",
    [
        (b"---\ntitle: X\nsummary: Y\n---\nok `<name>` and a < b\n", None),
        (b"---\ntitle: \"X\"\nsummary: 'Y'\n---\n", None),
        (b"## nope\n", "frontmatter block"),
        (b"---\ntitle: X\n---\n", "summary is required"),
        (b"---\ntitle: X\nsummary: Y\n---\nHi <b>x</b>\n", "raw HTML"),
        (b"---\ntitle: X\nsummary: Y\n---\n<!-- c -->\n", "raw HTML"),
        (b"---\ntitle: X\nsummary: Y\n---\n```\n<div>\n", "never closed"),
        (b"---\ntitle: X\nsummary: Y\n---\n```html\n<div>\n```\n", None),
        (b"\xff\xfe", "not valid UTF-8"),
    ],
)
def test_docs_problems_mirror_the_registry(readme, problem):
    problems = pp.docs_problems(readme)
    if problem is None:
        assert problems == []
    else:
        assert any(problem in p for p in problems), problems


def test_main_reports_published_unchanged_and_errors(registry_env, monkeypatch, capsys):
    responses = {
        "redis": (201, {}),
        "mysql": (200, {}),
        "postgres": (409, {"error": {"message": "lower than the released 99"}}),
    }
    sent = []

    def fake_publish(request):
        name = request.full_url.split("/plugs/")[1].split("/")[0]
        sent.append(name)
        return responses[name]

    monkeypatch.setattr(pp, "publish", fake_publish)
    assert pp.main(["redis", "mysql", "postgres"]) == 1
    out, err = capsys.readouterr()
    assert sorted(sent) == ["mysql", "postgres", "redis"]
    assert "published redis" in out
    assert "unchanged mysql" in out
    assert "postgres" in err and "HTTP 409" in err and "lower than" in err


def test_main_succeeds_when_everything_is_published(registry_env, monkeypatch):
    monkeypatch.setattr(pp, "publish", lambda request: (200, {}))
    assert pp.main([]) == 0


def test_main_requires_credentials(monkeypatch, capsys):
    for key in (
        "FIN_REGISTRY_URL",
        "FIN_REGISTRY_CLIENT_ID",
        "FIN_REGISTRY_CLIENT_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)
    assert pp.main(["redis"]) == 1
    assert "FIN_REGISTRY_URL" in capsys.readouterr().err


def test_main_rejects_unknown_plugs(registry_env, capsys):
    assert pp.main(["does-not-exist"]) == 1
    assert "does-not-exist" in capsys.readouterr().err


def test_dry_run_publishes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(pp, "publish", lambda request: pytest.fail("published"))
    assert pp.main(["--dry-run", "redis"]) == 0
    out = capsys.readouterr().out
    assert "would publish redis" in out and "with docs" in out


def test_build_request_marks_backfills():
    path = REPO_ROOT / "plugs" / "redis" / "redis.py"
    meta = pp.plug_metadata(path)
    plain = _parse_form(pp.build_request("https://r.test", "i", "s", path, meta))
    backfill = _parse_form(
        pp.build_request("https://r.test", "i", "s", path, meta, backfill=True)
    )
    assert "backfill" not in plain
    assert backfill["backfill"] == "true"
