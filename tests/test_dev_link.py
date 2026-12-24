"""scripts/dev_link.py — links each plug folder into Fin's plugs directory."""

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


def _all_plugs() -> list[str]:
    return sorted(p.parent.name for p in dl.plug_versions.plug_files())


def test_links_every_plug_folder(tmp_path):
    target = tmp_path / "plugs"
    dl.link_all(target)
    assert _names(target) == _all_plugs()
    link = target / "redis"
    assert link.is_symlink() and link.is_dir()
    assert link.resolve() == (PLUGS / "redis").resolve()
    # The plug file and its README both come along through the folder link.
    assert (link / "redis.py").is_file()
    assert (link / "README.md").is_file()


def test_relinking_is_idempotent_and_drops_stale_links(tmp_path):
    target = tmp_path / "plugs"
    target.mkdir()
    (target / "gone").symlink_to(PLUGS / "gone", target_is_directory=True)
    dl.link_all(target)
    log = dl.link_all(target)
    assert "gone" not in _names(target)
    assert _names(target) == _all_plugs()
    assert log and all(line.startswith("unchanged") for line in log)


def test_old_flat_file_links_are_migrated_to_folder_links(tmp_path):
    target = tmp_path / "plugs"
    target.mkdir()
    (target / "redis.py").symlink_to(PLUGS / "redis" / "redis.py")
    (target / "gone.py").symlink_to(PLUGS / "gone" / "gone.py")
    log = dl.link_all(target)
    assert "removed old flat link redis.py" in log
    assert "removed old flat link gone.py" in log
    assert _names(target) == _all_plugs()
    assert (target / "redis").resolve() == (PLUGS / "redis").resolve()
    assert (PLUGS / "redis" / "redis.py").is_file()  # the repo is untouched


def test_installed_plugs_are_kept_unless_forced(tmp_path):
    target = tmp_path / "plugs"
    (target / "redis").mkdir(parents=True)
    (target / "redis" / "redis.py").write_text("# installed from the registry\n")
    (target / "mysql.py").write_text("# installed flat by an older Fin\n")
    (target / "custom").mkdir()
    (target / "custom" / "custom.py").write_text("# someone else's plug\n")
    log = dl.link_all(target)
    assert any(line.startswith("skipped redis ") for line in log)
    assert any(line.startswith("skipped mysql ") for line in log)
    assert not (target / "redis").is_symlink()
    assert not (target / "mysql").exists()
    assert (target / "mysql.py").is_file()

    dl.link_all(target, force=True)
    assert (target / "redis").is_symlink()
    assert (target / "redis").resolve() == (PLUGS / "redis").resolve()
    assert (target / "mysql").is_symlink()
    assert not (target / "mysql.py").exists()
    assert (target / "custom" / "custom.py").read_text() == "# someone else's plug\n"
    assert (PLUGS / "redis" / "redis.py").is_file()  # the repo is untouched


def test_foreign_folder_link_is_kept_unless_forced(tmp_path):
    elsewhere = tmp_path / "other-checkout" / "redis"
    elsewhere.mkdir(parents=True)
    (elsewhere / "redis.py").write_text("# another checkout\n")
    target = tmp_path / "plugs"
    target.mkdir()
    (target / "redis").symlink_to(elsewhere, target_is_directory=True)
    log = dl.link_all(target)
    assert any(line.startswith("skipped redis ") for line in log)
    assert (target / "redis").resolve() == elsewhere.resolve()

    dl.link_all(target, force=True)
    assert (target / "redis").resolve() == (PLUGS / "redis").resolve()
    # Only the link was replaced — the other checkout is untouched.
    assert (elsewhere / "redis.py").read_text() == "# another checkout\n"


def test_replaces_the_old_whole_directory_symlink(tmp_path):
    target = tmp_path / "plugs"
    target.symlink_to(PLUGS)
    log = dl.link_all(target)
    assert not target.is_symlink() and target.is_dir()
    assert "replaced the old" in log[0]
    assert (target / "redis").is_symlink()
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
    (target / "redis.py").symlink_to(PLUGS / "redis" / "redis.py")  # old flat link
    (target / "custom").mkdir()
    (target / "custom" / "custom.py").write_text("x = 1\n")
    (target / "legacy.py").write_text("x = 1\n")
    dl.link_all(target, remove=True)
    assert _names(target) == ["custom", "legacy.py"]
    assert (PLUGS / "redis" / "redis.py").is_file()  # the repo is untouched


def test_remove_without_a_plugs_dir_is_a_no_op(tmp_path):
    target = tmp_path / "plugs"
    assert dl.link_all(target, remove=True) == []
    assert not target.exists()


def test_main_honours_fin_data_dir(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("FIN_DATA_DIR", str(tmp_path / "data"))
    assert dl.main([]) == 0
    target = tmp_path / "data" / "plugs"
    assert _names(target) == _all_plugs()
    assert dl.main(["--remove"]) == 0
    assert _names(target) == []
    assert f"done: {target}" in capsys.readouterr().out


def test_fin_data_dir_moves_the_target(monkeypatch, tmp_path):
    monkeypatch.setenv("FIN_DATA_DIR", str(tmp_path / "data"))
    assert dl.fin_plugs_dir() == tmp_path / "data" / "plugs"
    monkeypatch.delenv("FIN_DATA_DIR")
    assert dl.fin_plugs_dir() == Path.home() / ".fin" / "plugs"
    assert os.environ.get("FIN_DATA_DIR") is None
