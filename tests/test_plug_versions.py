"""scripts/plug_versions.py — per-plug version tags (``<plug>/<version>``).

Each test builds a throwaway git repo so tag/history logic is exercised for
real without depending on this repository's own tags.
"""

from __future__ import annotations

import importlib.util
import subprocess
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


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repo with a ``plugs/`` dir; ``pv`` is pointed at it."""
    root = tmp_path / "repo"
    (root / "plugs").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "commit.gpgsign", "false")
    _git(root, "config", "tag.gpgsign", "false")
    pv = _load_module()
    monkeypatch.setattr(pv, "REPO_ROOT", root)
    monkeypatch.setattr(pv, "PLUGS_DIR", root / "plugs")
    return root, pv


def _write_plug(root: Path, name: str, version: str, description: str = "d") -> None:
    cls = name.title().replace("-", "") + "Plug"
    (root / "plugs" / f"{name}.py").write_text(
        PLUG_TEMPLATE.format(
            cls=cls, name=name, version=version, description=description
        ),
        encoding="utf-8",
    )


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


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
        (plugs / f"{name}.py").write_text(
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
# tags
# --------------------------------------------------------------------------- #
def test_tagged_versions_ignores_non_plug_tags(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0")
    _commit(root, "add redis")
    for tag in ("redis/1.0.0", "redis/1.1.0", "1.0.3", "latest", "redis/beta"):
        _git(root, "tag", tag)
    assert pv.tagged_versions() == {"redis": {"1.0.0", "1.1.0"}}


def test_tagged_versions_accepts_revisions_and_short_versions(repo):
    root, pv = repo
    _write_plug(root, "redis", "8.12.2")
    _commit(root, "add redis")
    for tag in ("redis/8.12.2", "redis/8.12.2-1", "postgres/19.0", "redis/8.x"):
        _git(root, "tag", tag)
    assert pv.tagged_versions() == {
        "redis": {"8.12.2", "8.12.2-1"},
        "postgres": {"19.0"},
    }


def test_missing_lists_untagged_current_versions_at_head(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.1.0")
    _write_plug(root, "mysql", "2.0.0")
    head = _commit(root, "plugs")
    _git(root, "tag", "mysql/2.0.0")
    assert pv.missing_tags() == [("redis/1.1.0", head)]


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #
def test_check_passes_for_unchanged_released_and_new_versions(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/1.0.0")
    assert pv.check_tags() == []
    _write_plug(root, "redis", "1.1.0", description="new")  # bumped: fine
    assert pv.check_tags() == []


def test_check_rejects_change_without_version_bump(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/1.0.0")
    _write_plug(root, "redis", "1.0.0", description="changed")
    (problem,) = pv.check_tags()
    assert "redis" in problem and "new version" in problem


def test_check_rejects_version_going_backwards(repo):
    root, pv = repo
    _write_plug(root, "redis", "2.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/2.0.0")
    _write_plug(root, "redis", "1.5.0")
    (problem,) = pv.check_tags()
    assert "lower than the released 2.0.0" in problem
