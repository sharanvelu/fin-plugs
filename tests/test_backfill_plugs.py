"""scripts/backfill_plugs.py — renders and checks older major image lines."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def _load_module():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(
        "backfill_plugs", SCRIPTS / "backfill_plugs.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


bp = _load_module()

#: Image configs as the registry reports them (only the fields checked).
CONFIGS = {
    "postgres:16.16-alpine": {
        "Volumes": {"/var/lib/postgresql/data": {}},
        "Env": ["PGDATA=/var/lib/postgresql/data"],
    },
    "postgres:17.12-alpine": {
        "Volumes": {"/var/lib/postgresql/data": {}},
        "Env": ["PGDATA=/var/lib/postgresql/data"],
    },
    "postgres:18.7-alpine": {
        "Volumes": {"/var/lib/postgresql": {}},
        "Env": ["PGDATA=/var/lib/postgresql/18/docker"],
    },
    "mysql:8.4.13": {"Volumes": {"/var/lib/mysql": {}}},
    "redis:7.4.12-alpine": {"Volumes": {"/data": {}}},
    "mariadb:11.8.10": {"Volumes": {"/var/lib/mysql": {}}},
    "mongo:7.0.50": {"Volumes": {"/data/db": {}, "/data/configdb": {}}},
    "mongo:8.3.18": {"Volumes": {"/data/db": {}, "/data/configdb": {}}},
    "mcr.microsoft.com/mssql/server:2022-CU28-GDR1-ubuntu-22.04": {},
}


def test_every_backfill_is_an_older_major_pinned_exactly():
    current = bp.plug_versions.current_plugs()
    for plug, images in bp.BACKFILL.items():
        majors = [bp._major(bp.plug_versions.image_version(i)) for i in images]
        assert majors == sorted(set(majors)), plug  # one per major, oldest first
        assert majors[-1] < bp._major(current[plug]), plug


def test_render_pins_image_and_version():
    item = bp.render("redis", "redis:7.4.12-alpine", bp.base_source("redis"))
    assert item.version == "7.4.12"
    assert 'version = "7.4.12"' in item.source
    assert 'image="redis:7.4.12-alpine"' in item.source
    assert item.fixes == []


@pytest.mark.parametrize(
    ("image", "mount"),
    [
        ("postgres:16.16-alpine", '"/var/lib/postgresql/data"'),
        ("postgres:17.12-alpine", '"/var/lib/postgresql/data"'),
        ("postgres:18.7-alpine", '"/var/lib/postgresql"'),
    ],
)
def test_postgres_mount_follows_the_major(image, mount):
    item = bp.render("postgres", image, bp.base_source("postgres"))
    assert f"container={mount}" in item.source


def test_render_refuses_a_floating_tag():
    with pytest.raises(ValueError, match="not an exact image pin"):
        bp.render("redis", "redis:7-alpine", bp.base_source("redis"))


def test_check_passes_every_planned_version(capsys):
    items = bp.plan([])
    assert bp.check(items, fetch_config=CONFIGS.__getitem__) == []
    assert capsys.readouterr().out.count("ok ") == len(items)


def test_check_catches_an_unmounted_data_volume():
    # postgres 16 rendered without the mount fix (the 18+ parent mount).
    item = bp.render("postgres", "postgres:16.16-alpine", bp.base_source("postgres"))
    item.source = item.source.replace(bp._POSTGRES_17_MOUNT, bp._POSTGRES_18_MOUNT)
    problems = bp.check([item], fetch_config=CONFIGS.__getitem__)
    assert len(problems) == 1
    assert "VOLUME /var/lib/postgresql/data" in problems[0]
    assert "parent /var/lib/postgresql" in problems[0]


def test_mount_problems_rules():
    config = {"Volumes": {"/data": {}}, "Env": ["PGDATA=/srv/pg"]}
    assert bp.mount_problems(["/data", "/srv"], config) == []
    problems = bp.mount_problems(["/data"], config)
    assert problems == ["PGDATA=/srv/pg is outside every mount ['/data']"]
    assert bp.mount_problems([], {"Volumes": {"/x": {}}}, {"/x": "why"}) == []


def test_publish_sends_backfills_and_reports(monkeypatch, capsys):
    sent = []

    def fake_publish(request):
        sent.append(request)
        return 201, {}

    monkeypatch.setattr(bp.publish_plugs, "publish", fake_publish)
    items = bp.plan(["mongodb"])
    env = {
        "FIN_REGISTRY_URL": "https://r.test",
        "FIN_REGISTRY_CLIENT_ID": "i",
        "FIN_REGISTRY_CLIENT_SECRET": "s",
    }
    assert bp.publish(items, env) == 0
    assert len(sent) == 2
    assert all(b'name="backfill"\r\n\r\ntrue' in r.data for r in sent)
    out = capsys.readouterr().out
    assert "published mongodb 7.0.50" in out and "published mongodb 8.3.18" in out
