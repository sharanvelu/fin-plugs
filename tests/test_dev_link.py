"""scripts/dev_link.py — links each plug into Fin's flat plugs directory."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def _load_module():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("dev_link", SCRIPTS / "dev_link.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dl = _load_module()
PLUGS = dl.plug_versions.PLUGS_DIR


def _names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir())


def test_links_every_plug_flat(tmp_path):
    target = tmp_path / "plugs"
    dl.link_all(target)
    expected = sorted(f"{p.stem}.py" for p in dl.plug_versions.plug_files())
    assert _names(target) == expected
    link = target / "redis.py"
    assert link.is_symlink()
    assert link.resolve() == (PLUGS / "redis" / "redis.py").resolve()


def test_relinking_is_idempotent_and_drops_stale_links(tmp_path):
    target = tmp_path / "plugs"
    target.mkdir()
    (target / "gone.py").symlink_to(PLUGS / "gone" / "gone.py")
    dl.link_all(target)
    log = dl.link_all(target)
    assert "gone.py" not in _names(target)
    assert all(line.startswith("linked") for line in log)


def test_installed_plug_files_are_kept_unless_forced(tmp_path):
    target = tmp_path / "plugs"
    target.mkdir()
    (target / "redis.py").write_text("# installed from the registry\n")
    (target / "custom.py").write_text("# someone else's plug\n")
    log = dl.link_all(target)
    assert any("skipped redis.py" in line for line in log)
    assert not (target / "redis.py").is_symlink()
    dl.link_all(target, force=True)
    assert (target / "redis.py").is_symlink()
    assert (target / "custom.py").read_text() == "# someone else's plug\n"


def test_replaces_the_old_whole_directory_symlink(tmp_path):
    target = tmp_path / "plugs"
    target.symlink_to(PLUGS)
    log = dl.link_all(target)
    assert not target.is_symlink() and target.is_dir()
    assert "replaced the old" in log[0]
    assert (target / "redis.py").is_symlink()
    assert (PLUGS / "redis" / "redis.py").is_file()  # the repo is untouched


def test_refuses_a_directory_symlink_elsewhere(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target = tmp_path / "plugs"
    target.symlink_to(elsewhere)
    with pytest.raises(SystemExit, match="not to this repo"):
        dl.link_all(target)


def test_remove_deletes_only_links_into_the_repo(tmp_path):
    target = tmp_path / "plugs"
    dl.link_all(target)
    (target / "custom.py").write_text("x = 1\n")
    dl.link_all(target, remove=True)
    assert _names(target) == ["custom.py"]


def test_fin_data_dir_moves_the_target(monkeypatch, tmp_path):
    monkeypatch.setenv("FIN_DATA_DIR", str(tmp_path / "data"))
    assert dl.fin_plugs_dir() == tmp_path / "data" / "plugs"
    monkeypatch.delenv("FIN_DATA_DIR")
    assert dl.fin_plugs_dir() == Path.home() / ".fin" / "plugs"
    assert os.environ.get("FIN_DATA_DIR") is None
