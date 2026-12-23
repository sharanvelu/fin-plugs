"""scripts/plug_versions.py — the version scheme and registry immutability.

Registry tests run against a throwaway ``plugs/`` tree and a fake ``fetch``
standing in for the public registry API, so they never touch the network.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

PLUG_TEMPLATE = """from fincli.plugs.base import FinPlug


class {cls}(FinPlug):
    name = "{name}"
    version = "{version}"
    description = "{description}"
"""


def _load_module():
    path = REPO_ROOT / "scripts" / "plug_versions.py"
    spec = importlib.util.spec_from_file_location("plug_versions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- #
# pure helpers
# --------------------------------------------------------------------------- #
def test_version_key_orders_revisions_and_short_versions():
    pv = _load_module()
    versions = ["8.12.3", "8.12.2-1", "8.12.2", "19.0", "8.12.2-10", "8.12.2-2"]
    assert sorted(versions, key=pv.version_key) == [
        "8.12.2",
        "8.12.2-1",
        "8.12.2-2",
        "8.12.2-10",
        "8.12.3",
        "19.0",
    ]


@pytest.mark.parametrize(
    "image, expected",
    [
        ("redis:8.12.2-alpine", "8.12.2"),
        ("mysql:9.7.4", "9.7.4"),
        ("postgres:19.0-alpine", "19.0"),
        ("getmeili/meilisearch:v1.60.2", "1.60.2"),
        ("axllent/mailpit:v1.35.1", "1.35.1"),
        ("docker.io/pgsty/silo:RELEASE.2026-12-07T07-00-00Z", "2026.12.7"),
        ("mcr.microsoft.com/mssql/server:2025-CU11-GDR1-ubuntu-24.04", "2025.11.1"),
        ("mcr.microsoft.com/mssql/server:2025-CU9-ubuntu-22.04", "2025.9.0"),
        ("registry.example:5000/team/app:1.2.3", "1.2.3"),
        # not exact pins
        ("redis:8-alpine", None),
        ("mongo:9", None),
        ("axllent/mailpit:latest", None),
        ("quay.io/minio/minio", None),
        ("mcr.microsoft.com/mssql/server:2025-latest", None),
    ],
)
def test_image_version(image, expected):
    assert _load_module().image_version(image) == expected


def test_bundled_plugs_follow_the_version_scheme(monkeypatch):
    """Every plug in this repo: ASSET version == pinned image version."""
    assert _load_module().check_images() == []


def test_image_rule_exemptions_are_explained():
    pv = _load_module()
    assert pv.IMAGE_RULE_EXEMPT  # if empty, delete this test and the table
    assert all(reason.strip() for reason in pv.IMAGE_RULE_EXEMPT.values())


def test_check_images_flags_unpinned_and_mismatched(tmp_path, monkeypatch):
    pv = _load_module()
    plugs = tmp_path / "plugs"
    plugs.mkdir()
    asset = """from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType


class {cls}(FinPlug):
    name = "{name}"
    version = "{version}"
    plug_type = PlugType.ASSET
    description = "d"

    def asset_specs(self, env):
        return [ContainerSpec(service="{name}", image="{image}", container_name="fin_{name}")]
"""
    cases = {
        "good": ("Good", "8.12.2-1", "redis:8.12.2-alpine"),
        "floating": ("Floating", "8.0.0", "redis:8-alpine"),
        "wrong": ("Wrong", "1.0.0", "mysql:9.7.4"),
    }
    for name, (cls, version, image) in cases.items():
        (plugs / name).mkdir()
        (plugs / name / f"{name}.py").write_text(
            asset.format(cls=cls, name=name, version=version, image=image)
        )
    monkeypatch.setattr(pv, "PLUGS_DIR", plugs)
    problems = pv.check_images()
    assert len(problems) == 2
    assert any("floating" in p and "not pinned" in p for p in problems)
    assert any("wrong" in p and "must be 9.7.4" in p for p in problems)


def test_version_key_sorts_numerically():
    pv = _load_module()
    versions = ["1.10.0", "1.2.0", "2.0.0", "1.2.10"]
    assert sorted(versions, key=pv.version_key) == [
        "1.2.0",
        "1.2.10",
        "1.10.0",
        "2.0.0",
    ]


def test_declared_version_reads_class_attribute():
    pv = _load_module()
    source = PLUG_TEMPLATE.format(
        cls="R", name="redis", version="1.2.3", description=""
    )
    assert pv.declared_version(source) == "1.2.3"
    assert pv.declared_version("x = 1\n") is None


# --------------------------------------------------------------------------- #
# layout
# --------------------------------------------------------------------------- #
@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A ``plugs/`` tree with one folder per plug; ``pv`` is pointed at it."""
    pv = _load_module()
    plugs = tmp_path / "plugs"
    plugs.mkdir()
    monkeypatch.setattr(pv, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(pv, "PLUGS_DIR", plugs)
    return plugs, pv


def _write_plug(
    plugs: Path, name: str, version: str, readme: str | None = "docs"
) -> None:
    folder = plugs / name
    folder.mkdir(exist_ok=True)
    cls = name.title().replace("-", "") + "Plug"
    (folder / f"{name}.py").write_text(
        PLUG_TEMPLATE.format(cls=cls, name=name, version=version, description="d"),
        encoding="utf-8",
    )
    if readme is not None:
        (folder / "README.md").write_text(readme, encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_plug_files_lists_one_file_per_folder(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "1.0.0")
    _write_plug(plugs, "mysql", "1.0.0")
    (plugs / "empty").mkdir()
    (plugs / "__pycache__").mkdir()
    (plugs / "stray.py").write_text("x = 1\n")
    assert [p.relative_to(plugs).as_posix() for p in pv.plug_files()] == [
        "mysql/mysql.py",
        "redis/redis.py",
    ]
    assert pv.current_plugs() == {"mysql": "1.0.0", "redis": "1.0.0"}


def test_the_repo_uses_the_folder_layout():
    pv = _load_module()
    files = pv.plug_files()
    assert files, "no plugs found"
    assert all(p.parent.name == p.stem for p in files)


# --------------------------------------------------------------------------- #
# registry immutability
# --------------------------------------------------------------------------- #
class FakeRegistry:
    """Answers the two public endpoints check_registry reads."""

    def __init__(self):
        self.versions: dict[str, dict[str, dict]] = {}
        self.calls: list[str] = []

    def publish(self, name, version, sha256, docs_sha256=None):
        self.versions.setdefault(name, {})[version] = {
            "sha256": sha256,
            "docs_sha256": docs_sha256,
        }

    def __call__(self, url):
        self.calls.append(url)
        path = url.split("/api/v1/plugs/", 1)[1].split("/")
        name = path[0]
        if name not in self.versions:
            return 404, {"error": {"code": "not_found"}}
        if len(path) == 2:  # /versions
            pv = _load_module()
            latest = max(self.versions[name], key=pv.version_key)
            return 200, {"name": name, "latest_version": latest}
        version = path[2]
        if version not in self.versions[name]:
            return 404, {"error": {"code": "not_found"}}
        return 200, {"name": name, "version": version, **self.versions[name][version]}


def test_check_passes_unchanged_published_and_new_versions(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "8.12.2-1")
    _write_plug(plugs, "mysql", "9.7.5")
    _write_plug(plugs, "newplug", "1.0.0")
    registry = FakeRegistry()
    registry.publish(
        "redis",
        "8.12.2-1",
        _sha(plugs / "redis" / "redis.py"),
        _sha(plugs / "redis" / "README.md"),
    )
    registry.publish("mysql", "9.7.4", "x" * 64, "y" * 64)
    assert pv.check_registry(registry) == []
    assert registry.calls[0].startswith("https://fin.sharan.dev/api/v1/plugs/")


def test_check_rejects_a_changed_file_or_readme_of_a_published_version(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "8.12.2-1", readme="new docs")
    registry = FakeRegistry()
    registry.publish("redis", "8.12.2-1", "0" * 64, "1" * 64)
    problems = pv.check_registry(registry)
    assert len(problems) == 2
    assert "redis.py changed" in problems[0] and "new version" in problems[0]
    assert "README.md changed" in problems[1] and "immutable" in problems[1]


def test_check_rejects_adding_docs_to_a_version_published_without(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "8.12.2")
    registry = FakeRegistry()
    registry.publish("redis", "8.12.2", _sha(plugs / "redis" / "redis.py"), None)
    (problem,) = pv.check_registry(registry)
    assert "published without docs" in problem


def test_check_rejects_a_version_below_the_latest(tree):
    plugs, pv = tree
    _write_plug(plugs, "postgres", "17.12")
    registry = FakeRegistry()
    registry.publish("postgres", "19.0", "a" * 64, "b" * 64)
    (problem,) = pv.check_registry(registry)
    assert "lower than the published 19.0" in problem


def test_check_rejects_a_malformed_version(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "8.x")
    (problem,) = pv.check_registry(FakeRegistry())
    assert "not a plug version" in problem


def test_check_reports_an_unreachable_registry(tree):
    plugs, pv = tree
    _write_plug(plugs, "redis", "1.0.0")

    def down(url):
        raise OSError("connection refused")

    (problem,) = pv.check_registry(down)
    assert "could not reach the registry" in problem and "--offline" in problem

    (problem,) = pv.check_registry(lambda url: (503, None))
    assert "HTTP 503" in problem


def test_registry_url_is_configurable(tree, monkeypatch):
    plugs, pv = tree
    _write_plug(plugs, "redis", "1.0.0")
    monkeypatch.setenv("FIN_REGISTRY_URL", "https://mirror.test/")
    registry = FakeRegistry()
    pv.check_registry(registry)
    assert registry.calls[0] == "https://mirror.test/api/v1/plugs/redis/versions/1.0.0"


def test_offline_check_skips_the_registry(monkeypatch):
    pv = _load_module()
    monkeypatch.setattr(pv, "check_registry", lambda: pytest.fail("network"))
    assert pv.check(offline=True) == []
