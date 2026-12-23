"""scripts/plug_manifest.py — the generated facts behind each plug's docs page."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def _load_module():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(
        "plug_manifest", SCRIPTS / "plug_manifest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pm = _load_module()


def _manifest(name: str) -> dict:
    return pm.build_manifest(REPO_ROOT / "plugs" / name / f"{name}.py")


def test_asset_manifest_describes_the_shared_container():
    m = _manifest("postgres")
    assert m["schema"] == 1
    assert m["name"] == "postgres" and m["type"] == "ASSET"
    assert m["env"] == [] and m["commands"] == []
    (container,) = m["containers"]
    assert container["container_name"] == "fin_postgres"
    assert container["image"].startswith("postgres:")
    assert container["ports"] == ["5432:5432/tcp"]
    assert container["volumes"] == ["fin_asset_postgres:/var/lib/postgresql:rw"]


def test_app_manifest_has_env_commands_and_a_portable_container():
    m = _manifest("laravel")
    env = {v["name"]: v for v in m["env"]}
    assert env["FIN_SITE"]["required"] is True
    assert env["FIN_COMPOSER_VERSION"] == {
        "name": "FIN_COMPOSER_VERSION",
        "required": False,
        "default": "2",
        "choices": ["1", "2"],
        "type": "str",
        "description": "Composer major version",
    }
    commands = {c["name"]: c for c in m["commands"]}
    assert commands["artisan"]["aliases"] == ["art"]
    assert commands["artisan"]["help"]
    assert [c["name"] for c in m["commands"]][0] == "artisan"  # declared order
    (container,) = m["containers"]
    assert container["container_name"] == "<project>-web"
    assert container["image"] == "sharanvelu/laravel-php:latest"  # the default
    assert container["ports"] == ["80/tcp"]  # unpublished: Traefik routes it
    assert container["workdir_mount"] == "/var/www/html"
    assert container["volumes"] == ["~/.composer:/root/.composer:rw"]


def test_int_env_vars_report_their_type():
    env = {v["name"]: v for v in _manifest("django")["env"]}
    assert env["FIN_DJANGO_PORT"]["type"] == "int"


def test_paths_never_leak_the_machine():
    home = str(Path.home())
    for folder in sorted((REPO_ROOT / "plugs").iterdir()):
        if folder.is_dir() and not folder.name.startswith((".", "_")):
            text = pm.manifest_bytes(folder / f"{folder.name}.py").decode()
            assert home not in text, f"{folder.name}: manifest contains {home}"
            assert "__fin_project__" not in text


def test_portable_rewrites_home_and_project_only():
    home = str(Path.home())
    assert pm._portable(f"{home}/.composer") == "~/.composer"
    assert pm._portable(home) == "~"
    assert pm._portable("/__fin_project__/src") == "<project>/src"
    assert pm._portable(f"{home}x/data") == f"{home}x/data"
    assert pm._portable("fin_asset_mysql") == "fin_asset_mysql"


def test_output_is_deterministic_json():
    path = REPO_ROOT / "plugs" / "redis" / "redis.py"
    first = pm.manifest_bytes(path)
    assert first == pm.manifest_bytes(path)
    assert first.endswith(b"\n")
    assert json.loads(first)["name"] == "redis"
    assert list(json.loads(first)) == sorted(json.loads(first))


def test_cli_prints_a_manifest(capsys):
    assert pm.main(["redis"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "redis"


def test_cli_rejects_an_unknown_plug(capsys):
    assert pm.main(["nope"]) == 1
    assert "no such plug" in capsys.readouterr().err


def test_a_plug_that_fails_to_load_is_an_error(tmp_path):
    broken = tmp_path / "broken" / "broken.py"
    broken.parent.mkdir()
    broken.write_text("import does_not_exist\n")
    with pytest.raises(SystemExit, match="failed to load"):
        pm.build_manifest(broken)
