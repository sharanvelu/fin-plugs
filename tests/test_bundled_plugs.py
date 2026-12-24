"""Tests for the bundled plugs (Laravel/Django apps + MySQL/Redis/Postgres/Minio/OpenSearch assets).

These load the *real* plugs in this repository, exercising the plug contracts
(env spec, primary/asset specs, command maps) through the real fincli loader.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fincli.config import Config
from fincli.core.env import ProjectEnv
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping

try:  # current fincli: single-file loader (flat or per-plug-folder layout)
    from fincli.plugs.loader import load_plug_file as _loader_load
except ImportError:  # released fincli: legacy dir loader with a type argument
    from fincli.plugs.loader import load_plug_dir as _legacy_load

    def _loader_load(py):
        # The PlugType argument is a placeholder — assertions use the
        # declared ``instance.plug_type``, never this value.
        return _legacy_load(py.with_suffix(""), PlugType.APP)


REPO_ROOT = Path(__file__).resolve().parent.parent
#: Every bundled plug is one folder: plugs/<name>/<name>.py (+ README.md).
PLUGS_DIR = REPO_ROOT / "plugs"


def load_plug(name: str):
    """Load ``plugs/<name>/<name>.py`` directly through the real loader."""
    return _loader_load(PLUGS_DIR / name / f"{name}.py")


def _env(tmp_path, **values):
    return ProjectEnv(cwd=tmp_path, values=dict(values))


def test_laravel_loads():
    lp = load_plug("laravel")
    assert lp is not None
    assert lp.instance.plug_type is PlugType.APP
    assert lp.instance.name == "laravel"


def test_laravel_env_spec():
    lp = load_plug("laravel")
    spec = lp.instance.env_spec()
    names = {v.name for v in spec.variables}
    assert "FIN_SITE" in names
    assert "FIN_PHP_VERSION" in names
    assert "FIN_COMPOSER_VERSION" in names
    # FIN_SITE is required
    site_var = next(v for v in spec.variables if v.name == "FIN_SITE")
    assert site_var.required is True


def test_laravel_primary_spec(tmp_path):
    lp = load_plug("laravel")
    spec = lp.instance.primary_spec(
        _env(tmp_path, FIN_SITE="app.localhost", FIN_PHP_VERSION="8.3")
    )
    assert spec.service == "web"
    assert spec.image == "sharanvelu/laravel-php:8.3"
    assert spec.web_exposed is True
    assert spec.web_port == 80
    assert spec.workdir_mount == "/var/www/html"
    # Laravel opts into installing ~/.fin/certs (Debian image → spec defaults).
    assert spec.install_certs is True
    assert spec.cert_dir == "/usr/local/share/ca-certificates"
    assert spec.cert_update_cmd == ["update-ca-certificates"]


def test_laravel_primary_spec_custom_image(tmp_path):
    lp = load_plug("laravel")
    spec = lp.instance.primary_spec(_env(tmp_path, FIN_DOCKER_IMAGE="custom/image:tag"))
    assert spec.image == "custom/image:tag"


def test_laravel_commands():
    lp = load_plug("laravel")
    cmds = lp.instance.commands()
    for name in ("artisan", "composer", "tinker", "migrate", "bash", "php"):
        assert name in cmds
    # artisan has an alias
    assert "art" in cmds["artisan"].aliases


class FakeCtx:
    """Records the args/kwargs a plug command handler passes to ctx.exec().

    Mirrors the real PlugContext.exec signature, including the ``interactive``
    kwarg used by REPL/shell handlers (tinker, bash).
    """

    def __init__(self):
        self.calls = []

    def exec(self, cmd, *, workdir=None, interactive=False):
        self.calls.append({"cmd": cmd, "workdir": workdir, "interactive": interactive})
        return 0


def test_laravel_artisan_handler_delegates(tmp_path):
    lp = load_plug("laravel")
    cmds = lp.instance.commands()

    ctx = FakeCtx()
    rc = cmds["artisan"].handler(ctx, ["migrate", "--seed"])
    assert rc == 0
    assert ctx.calls[0]["cmd"] == ["php", "artisan", "migrate", "--seed"]
    assert ctx.calls[0]["workdir"] == "/var/www/html"


def test_laravel_migrate_subcommands(tmp_path):
    lp = load_plug("laravel")
    cmds = lp.instance.commands()

    ctx = FakeCtx()
    cmds["migrate"].handler(ctx, ["fresh"])
    assert ctx.calls[0]["cmd"] == ["php", "artisan", "migrate:fresh"]


# --------------------------------------------------------------------------- #
# Interactive contract.
# --------------------------------------------------------------------------- #
def test_laravel_tinker_is_interactive():
    lp = load_plug("laravel")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds["tinker"].handler(ctx, [])
    assert ctx.calls[0]["interactive"] is True


def test_laravel_bash_is_interactive():
    lp = load_plug("laravel")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds["bash"].handler(ctx, [])
    assert ctx.calls[0]["interactive"] is True


# artisan/composer wrappers run interactively so prompts (vendor:publish,
# make:model, migrate's production guard, composer prompts, …) work. The
# interactive path falls back to streaming when there's no TTY, so CI is fine.
@pytest.mark.parametrize(
    "name,args",
    [
        ("artisan", ["vendor:publish"]),
        ("artisan", ["list"]),
        ("composer", ["install"]),
        ("migrate", []),
        ("seed", []),
        ("make", ["model", "Post"]),
        ("queue", ["work"]),
    ],
)
def test_laravel_artisan_wrappers_are_interactive(name, args):
    lp = load_plug("laravel")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds[name].handler(ctx, args)
    assert ctx.calls[0]["interactive"] is True


# Genuinely non-interactive helpers stay non-interactive (they still get colour
# via the streamed TTY path, just no stdin attached).
@pytest.mark.parametrize("name,args", [("phpunit", []), ("php", ["-v"])])
def test_laravel_oneshot_handlers_not_interactive(name, args):
    lp = load_plug("laravel")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds[name].handler(ctx, args)
    assert ctx.calls[0]["interactive"] is False


# --------------------------------------------------------------------------- #
# Django app plug
# --------------------------------------------------------------------------- #
def test_django_loads():
    lp = load_plug("django")
    assert lp is not None
    assert lp.instance.plug_type is PlugType.APP
    assert lp.instance.name == "django"


def test_django_env_spec():
    lp = load_plug("django")
    spec = lp.instance.env_spec()
    names = {v.name for v in spec.variables}
    assert {
        "FIN_SITE",
        "FIN_PYTHON_VERSION",
        "FIN_DJANGO_PORT",
        "FIN_REQUIREMENTS",
    } <= names
    site_var = next(v for v in spec.variables if v.name == "FIN_SITE")
    assert site_var.required is True
    py_var = next(v for v in spec.variables if v.name == "FIN_PYTHON_VERSION")
    assert py_var.default == "3.12"


def test_django_primary_spec(tmp_path):
    lp = load_plug("django")
    spec = lp.instance.primary_spec(_env(tmp_path, FIN_SITE="app.localhost"))
    assert spec.service == "web"
    assert spec.image == "python:3.12-slim"  # default
    assert spec.web_exposed is True
    assert spec.web_port == 8000
    assert spec.workdir_mount == "/app"
    assert spec.extra.get("working_dir") == "/app"
    # autoreloading dev server + dependency install on start
    joined = " ".join(spec.command)
    assert "manage.py runserver 0.0.0.0:8000" in joined
    assert "pip install --prefer-binary -r" in joined
    # warm pip cache volume
    assert any(v.host == "fin_pip_cache" for v in spec.volumes)
    # live-output env
    assert spec.environment.get("PYTHONUNBUFFERED") == "1"


def test_django_apt_packages_opt_in(tmp_path):
    lp = load_plug("django")
    # Default: no apt step in the startup command.
    spec = lp.instance.primary_spec(_env(tmp_path, FIN_SITE="x.localhost"))
    assert "apt-get install" not in " ".join(spec.command)
    assert spec.environment.get("FIN_APT_PACKAGES") == ""

    # Opt-in: apt-install runs before pip and the packages reach the container env.
    spec2 = lp.instance.primary_spec(
        _env(
            tmp_path,
            FIN_SITE="x.localhost",
            FIN_APT_PACKAGES="build-essential libpq-dev",
        )
    )
    joined = " ".join(spec2.command)
    assert "apt-get install" in joined
    assert joined.index("apt-get install") < joined.index(
        "pip install"
    )  # apt before pip
    assert spec2.environment["FIN_APT_PACKAGES"] == "build-essential libpq-dev"


def test_django_primary_spec_custom_version_and_port(tmp_path):
    lp = load_plug("django")
    spec = lp.instance.primary_spec(
        _env(
            tmp_path,
            FIN_SITE="x.localhost",
            FIN_PYTHON_VERSION="3.11",
            FIN_DJANGO_PORT="9000",
        )
    )
    assert spec.image == "python:3.11-slim"
    assert spec.web_port == 9000
    assert "runserver 0.0.0.0:9000" in " ".join(spec.command)


def test_django_primary_spec_custom_image_and_bad_port(tmp_path):
    lp = load_plug("django")
    spec = lp.instance.primary_spec(
        _env(
            tmp_path,
            FIN_DOCKER_IMAGE="myorg/django:dev",
            FIN_DJANGO_PORT="not-a-number",
        )
    )
    assert spec.image == "myorg/django:dev"
    assert spec.web_port == 8000  # falls back safely


def test_django_forwards_project_env_strips_control_vars(tmp_path):
    lp = load_plug("django")
    spec = lp.instance.primary_spec(
        _env(
            tmp_path,
            FIN_SITE="x.localhost",  # control var → must NOT be forwarded
            FIN_PYTHON_VERSION="3.11",  # control var → must NOT be forwarded
            DJANGO_MYSQL_HOST="fin_mysql",  # app var → must be forwarded
            SECRET_KEY="s3cret",  # app var → must be forwarded
        )
    )
    env = spec.environment
    assert env["DJANGO_MYSQL_HOST"] == "fin_mysql"
    assert env["SECRET_KEY"] == "s3cret"
    assert "FIN_SITE" not in env
    assert "FIN_PYTHON_VERSION" not in env
    # plug runtime vars still set
    assert env["PYTHONUNBUFFERED"] == "1"


def test_django_commands():
    lp = load_plug("django")
    cmds = lp.instance.commands()
    for name in (
        "manage",
        "migrate",
        "makemigrations",
        "shell",
        "createsuperuser",
        "collectstatic",
        "test",
        "startapp",
        "pip",
        "python",
        "bash",
    ):
        assert name in cmds
    assert "mm" in cmds["makemigrations"].aliases
    assert "csu" in cmds["createsuperuser"].aliases
    assert "py" in cmds["python"].aliases


def test_django_manage_passthrough():
    lp = load_plug("django")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds["manage"].handler(ctx, ["migrate", "--noinput"])
    assert ctx.calls[0]["cmd"] == ["python", "manage.py", "migrate", "--noinput"]
    assert ctx.calls[0]["workdir"] == "/app"
    assert ctx.calls[0]["interactive"] is False


@pytest.mark.parametrize("name", ["shell", "dbshell", "createsuperuser", "bash"])
def test_django_interactive_handlers(name):
    lp = load_plug("django")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds[name].handler(ctx, [])
    assert ctx.calls[0]["interactive"] is True


def test_django_manage_interactive_for_prompting_subcommands():
    lp = load_plug("django")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds["manage"].handler(ctx, ["createsuperuser"])
    assert ctx.calls[0]["interactive"] is True


def test_django_python_repl_is_interactive_with_no_args():
    lp = load_plug("django")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds["python"].handler(ctx, [])  # REPL → interactive
    assert ctx.calls[0]["interactive"] is True
    ctx2 = FakeCtx()
    cmds["python"].handler(ctx2, ["-c", "print(1)"])  # one-shot → not
    assert ctx2.calls[0]["interactive"] is False


@pytest.mark.parametrize(
    "name,args", [("migrate", []), ("collectstatic", []), ("test", [])]
)
def test_django_oneshot_handlers_not_interactive(name, args):
    lp = load_plug("django")
    cmds = lp.instance.commands()
    ctx = FakeCtx()
    cmds[name].handler(ctx, args)
    assert ctx.calls[0]["interactive"] is False


# --------------------------------------------------------------------------- #
# Asset plugs
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "plug_name,expected_image,container_name",
    [
        ("mysql", "mysql:9.7.4", "fin_mysql"),
        ("postgres", "postgres:19.0-alpine", "fin_postgres"),
        ("redis", "redis:8.12.2-alpine", "fin_redis"),
        ("minio", "quay.io/minio/minio", "fin_minio"),
        ("opensearch", "opensearchproject/opensearch:3.10.1", "fin_opensearch"),
        (
            "opensearch-dashboards",
            "opensearchproject/opensearch-dashboards:3.10.0",
            "fin_opensearch_dashboards",
        ),
        ("mariadb", "mariadb:12.3.4", "fin_mariadb"),
        ("memcached", "memcached:1.6.47-alpine", "fin_memcached"),
        ("mongodb", "mongo:9.0.9", "fin_mongodb"),
        ("meilisearch", "getmeili/meilisearch:v1.60.2", "fin_meilisearch"),
        ("mailpit", "axllent/mailpit:v1.35.1", "fin_mailpit"),
        (
            "mssql",
            "mcr.microsoft.com/mssql/server:2025-CU11-GDR1-ubuntu-24.04",
            "fin_mssql",
        ),
        ("dynamodb", "amazon/dynamodb-local:3.3.2", "fin_dynamodb"),
        ("sqs", "softwaremill/elasticmq-native:1.7.1", "fin_sqs"),
        (
            "silo",
            "docker.io/pgsty/silo:RELEASE.2026-12-07T07-00-00Z",
            "fin_silo",
        ),
    ],
)
def test_asset_plugs(tmp_path, plug_name, expected_image, container_name):
    lp = load_plug(plug_name)
    assert lp is not None
    assert lp.instance.plug_type is PlugType.ASSET
    specs = lp.instance.asset_specs(_env(tmp_path))
    assert len(specs) == 1
    spec = specs[0]
    assert spec.image == expected_image
    assert spec.container_name == container_name


@pytest.mark.parametrize(
    "plug_name,container_name,image",
    [
        ("postgres", "fin_postgres", "postgres:19.0-alpine"),
        ("redis", "fin_redis", "redis:8.12.2-alpine"),
    ],
)
def test_asset_spec_has_ports_and_volumes(tmp_path, plug_name, container_name, image):
    lp = load_plug(plug_name)
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.container_name == container_name
    assert spec.image == image
    assert spec.ports  # at least one published port
    assert spec.volumes  # at least one persistent volume


def test_mysql_uses_config_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_USERNAME", "fin")
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("mysql")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.environment["MYSQL_USER"] == "fin"
    assert spec.environment["MYSQL_PASSWORD"] == "password"


def test_minio_spec(tmp_path):
    lp = load_plug("minio")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    # S3 API on 9000, web console on 9001, both published to the host.
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(9000, 9000), (9001, 9001)}
    # The console is served by `server --console-address :9001` and routed
    # by Traefik (web-exposed asset).
    assert spec.command == ["server", "/data", "--console-address", ":9001"]
    assert spec.web_exposed is True
    assert spec.web_port == 9001
    # Data persists in a host directory mounted at /data.
    assert spec.volumes and spec.volumes[0].container == "/data"


def test_opensearch_spec(tmp_path):
    lp = load_plug("opensearch")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    # REST API on 9200, Performance Analyzer on 9600, both published.
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(9200, 9200), (9600, 9600)}
    env = spec.environment
    # Single node — no discovery.seed_hosts (rejected in single-node mode).
    assert env["discovery.type"] == "single-node"
    assert "discovery.seed_hosts" not in env
    # Local-dev setup: security plugin off, no demo config, bounded heap.
    assert env["DISABLE_SECURITY_PLUGIN"] == "true"
    assert env["DISABLE_INSTALL_DEMO_CONFIG"] == "true"
    assert env["OPENSEARCH_JAVA_OPTS"] == "-Xms512m -Xmx512m"
    # memory_lock requires the memlock ulimit (plain dicts — no docker import).
    assert env["bootstrap.memory_lock"] == "true"
    ulimits = {u["name"]: u for u in spec.extra["ulimits"]}
    assert ulimits["memlock"] == {"name": "memlock", "soft": -1, "hard": -1}
    assert ulimits["nofile"] == {"name": "nofile", "soft": 65536, "hard": 65536}
    # Data persists in a named volume.
    assert spec.volumes and spec.volumes[0].container == "/usr/share/opensearch/data"
    # The API is not a web UI — not Traefik-routed.
    assert spec.web_exposed is False


def test_opensearch_dashboards_spec(tmp_path):
    lp = load_plug("opensearch-dashboards")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(5601, 5601)}
    # Web UI routed by Traefik (web-exposed asset).
    assert spec.web_exposed is True
    assert spec.web_port == 5601
    env = spec.environment
    # Talks to the shared cluster from the opensearch plug, security off on
    # both sides — no credentials.
    assert env["OPENSEARCH_HOSTS"] == '["http://fin_opensearch:9200"]'
    assert env["DISABLE_SECURITY_DASHBOARDS_PLUGIN"] == "true"
    assert "OPENSEARCH_USERNAME" not in env
    assert "OPENSEARCH_PASSWORD" not in env
    # Enhanced Discover experience: whitelisted settings via env vars,
    # explore.enabled (not whitelisted) as a CLI override.
    assert env["DATA_SOURCE_ENABLED"] == "true"
    assert env["WORKSPACE_ENABLED"] == "true"
    assert spec.command == ["--explore.enabled=true"]


def test_minio_uses_config_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_USERNAME", "fin")
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("minio")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.environment["MINIO_ROOT_USER"] == "fin"
    assert spec.environment["MINIO_ROOT_PASSWORD"] == "password"


def test_silo_spec(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_USERNAME", "fin")
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("silo")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    # Same host ports as minio (9000/9001), so the two can't run together.
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(9000, 9000), (9001, 9001)}
    assert spec.command == ["server", "/data", "--console-address", ":9001"]
    assert spec.web_exposed is True
    assert spec.web_port == 9001
    assert spec.volumes and spec.volumes[0].container == "/data"
    assert spec.environment["MINIO_ROOT_USER"] == "fin"
    assert spec.environment["MINIO_ROOT_PASSWORD"] == "password"


def test_mariadb_uses_config_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_USERNAME", "fin")
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("mariadb")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.environment["MARIADB_USER"] == "fin"
    assert spec.environment["MARIADB_PASSWORD"] == "password"
    assert spec.environment["MARIADB_ROOT_PASSWORD"] == "password"
    # Older data volumes are upgraded in place after an image bump.
    assert spec.environment["MARIADB_AUTO_UPGRADE"] == "1"


def test_postgres_volume_mounts_parent_data_dir(tmp_path):
    # Postgres 18+ images store data under /var/lib/postgresql/<major>/docker
    # and refuse a volume on the legacy /var/lib/postgresql/data path.
    lp = load_plug("postgres")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert [v.container for v in spec.volumes] == ["/var/lib/postgresql"]
    assert spec.volumes[0].host == "fin_asset_postgres"


def test_memcached_spec(tmp_path):
    lp = load_plug("memcached")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.ports == [PortMapping(container=11211, host=11211)]
    # Pure in-memory cache: no persistent volume, no credentials.
    assert not spec.volumes
    assert not spec.environment


def test_mongodb_uses_config_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_USERNAME", "fin")
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("mongodb")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.environment["MONGO_INITDB_ROOT_USERNAME"] == "fin"
    assert spec.environment["MONGO_INITDB_ROOT_PASSWORD"] == "password"
    assert spec.volumes and spec.volumes[0].container == "/data/db"


def test_meilisearch_spec(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("meilisearch")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.environment["MEILI_MASTER_KEY"] == "password"
    assert spec.web_exposed is True
    assert spec.web_port == 7700


def test_mailpit_spec(tmp_path):
    lp = load_plug("mailpit")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(1025, 1025), (8025, 8025)}
    assert spec.web_exposed is True
    assert spec.web_port == 8025


def test_mssql_sa_password_meets_complexity(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "ASSET_PASSWORD", "password")
    lp = load_plug("mssql")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    sa_password = spec.environment["MSSQL_SA_PASSWORD"]
    assert spec.environment["ACCEPT_EULA"] == "Y"
    # SQL Server requires 3 of {upper, lower, digit, symbol} across 8+ chars.
    assert len(sa_password) >= 8
    assert any(c.islower() for c in sa_password)
    assert any(c.isupper() for c in sa_password)
    assert any(c.isdigit() for c in sa_password)


def test_dynamodb_spec(tmp_path):
    lp = load_plug("dynamodb")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    assert spec.ports == [PortMapping(container=8000, host=8000)]
    assert spec.volumes and spec.volumes[0].container == "/home/dynamodblocal/data"


def test_sqs_spec(tmp_path):
    lp = load_plug("sqs")
    spec = lp.instance.asset_specs(_env(tmp_path))[0]
    ports = {(p.container, p.host) for p in spec.ports}
    assert ports == {(9324, 9324), (9325, 9325)}
    assert spec.web_exposed is True
    assert spec.web_port == 9325
