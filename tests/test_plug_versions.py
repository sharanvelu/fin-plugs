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


def test_missing_lists_untagged_current_versions_at_head(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.1.0")
    _write_plug(root, "mysql", "2.0.0")
    head = _commit(root, "plugs")
    _git(root, "tag", "mysql/2.0.0")
    assert pv.missing_tags() == [("redis/1.1.0", head)]


def test_backfill_pins_each_version_to_its_newest_commit(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0", description="first")
    _commit(root, "redis 1.0.0")
    _write_plug(root, "redis", "1.0.0", description="fixed")
    last_100 = _commit(root, "redis 1.0.0 fix")
    _write_plug(root, "redis", "1.1.0")
    last_110 = _commit(root, "redis 1.1.0")
    assert sorted(pv.backfill_tags()) == [
        ("redis/1.0.0", last_100),
        ("redis/1.1.0", last_110),
    ]
    _git(root, "tag", "redis/1.0.0", last_100)
    assert pv.backfill_tags() == [("redis/1.1.0", last_110)]


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #
def test_check_passes_for_unchanged_released_and_new_versions(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/1.0.0")
    assert pv.check() == []
    _write_plug(root, "redis", "1.1.0", description="new")  # bumped: fine
    assert pv.check() == []


def test_check_rejects_change_without_version_bump(repo):
    root, pv = repo
    _write_plug(root, "redis", "1.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/1.0.0")
    _write_plug(root, "redis", "1.0.0", description="changed")
    (problem,) = pv.check()
    assert "redis" in problem and "bump" in problem


def test_check_rejects_version_going_backwards(repo):
    root, pv = repo
    _write_plug(root, "redis", "2.0.0")
    _commit(root, "redis")
    _git(root, "tag", "redis/2.0.0")
    _write_plug(root, "redis", "1.5.0")
    (problem,) = pv.check()
    assert "lower than the released 2.0.0" in problem
