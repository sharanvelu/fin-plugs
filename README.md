# fin-plugs

[![tests](https://github.com/sharanvelu/fin-plugs/actions/workflows/tests.yml/badge.svg)](https://github.com/sharanvelu/fin-plugs/actions/workflows/tests.yml)
[![publish](https://github.com/sharanvelu/fin-plugs/actions/workflows/publish.yml/badge.svg)](https://github.com/sharanvelu/fin-plugs/actions/workflows/publish.yml)

> The plug library for [Fin](https://github.com/sharanvelu/fin) — declarative
> container recipes for local development.

This repository holds the **plugs** that Fin (`fincli`) loads at runtime. It is
deliberately separate from the tool: `fincli` ships as a compiled binary, while
plugs stay plain `.py` files on disk that the binary discovers and imports. The
plugs here contain **no Docker code** — each one is a small declarative class
describing containers (`ContainerSpec`) and commands (`PlugCommand`); Fin's
orchestrator acts on its behalf.

---

## Layout

```
plugs/              one folder per plug; the folder name IS the plug name
  laravel/
    laravel.py      APP — Laravel / PHP (nginx + php-fpm + supervisord image)
    README.md       its docs page (frontmatter + Markdown)
  django/           APP — Django (python:<ver>-slim + runserver, live autoreload)
  mysql/ postgres/ redis/ mariadb/ mongodb/ mssql/ memcached/ meilisearch/
  opensearch/ opensearch-dashboards/ minio/ silo/ mailpit/ dynamodb/ sqs/
                    ASSET — one shared fin_<service> container each
scripts/            plug_versions.py — version scheme + registry immutability check;
                    plug_manifest.py — generates a plug's manifest.json;
                    publish_plugs.py — uploads plug versions + docs to the registry;
                    backfill_plugs.py — publishes older major image lines;
                    dev_link.py — links the plugs into ~/.fin/plugs
tests/              pytest suite exercising the real plugs above
```

Each plug folder `plugs/<name>/` holds exactly two files:

- **`<name>.py`** — one class subclassing `fincli.plugs.base.FinPlug`, whose
  declared `name` equals the folder name. The plug's type (APP / ASSET /
  GLOBAL) is declared in-class via `plug_type`.
- **`README.md`** — the plug's documentation: a frontmatter with `title` and
  `summary`, then Markdown prose (overview, a usage `.env` example,
  connection details, notes). Env vars, commands and containers are **not**
  written by hand: they are generated from the plug
  (`scripts/plug_manifest.py`) and rendered from that.

## Distribution — the plug registry

Plugs are distributed by the **Fin plug registry**, hosted by the Fin docs
site (the `fin-site` repo; see its `REGISTRY.md`). On every push to `master`,
CI publishes each plug's current version — the file, its `README.md` and the
generated `manifest.json` — to the registry (`scripts/publish_plugs.py`).

- The fin CLI installs from the registry's public API: `fin plugs search`,
  `fin plugs install <name> [--version=X]`, `update`, `rollback`. Downloads
  are checked against each version's sha256.
- The docs site renders every plug's page from the same registry: the latest
  version at `/docs/plugs/<name>`, any version at
  `/docs/plugs/<name>/<version>`. Docs are versioned with the plug, so each
  version shows the docs it was published with.

Published versions are **immutable** — the file *and* the README. Any change
to either needs a new version.

### Plug versions

An asset plug's version **is the version of the image it runs** — the `redis`
plug `8.12.2` runs `redis:8.12.2-alpine` — so images are always pinned to an
exact tag. A plug-only change (same image, including a README change) adds a
revision: `8.12.2-1`, `8.12.2-2`. App plugs whose image comes from your
`.env` (laravel, django) keep their own versions (`1.0.0`, …), as does `minio`
for now: MinIO no longer publishes public images, so it has no exact tag to
pin.

```bash
fin plugs search redis                       # latest + every available version
fin plugs install redis --version=8.12.2-1   # a specific version
fin plugs update redis                       # to the latest
fin plugs rollback redis                     # back to the version update replaced
```

The Plugs Gate rejects a PR that changes an already published version (file
or README), lowers a version, or whose asset version doesn't match its image
(`python3 scripts/plug_versions.py check`, which reads the registry's public
API). Older major image lines (e.g. `postgres` 17.12) are published with
`scripts/backfill_plugs.py`.

Installed plugs land in `PLUGS_DIR`, fixed at `~/.fin/plugs` (it moves with
`FIN_DATA_DIR`), as flat `<name>.py` files. A broken plug logs a warning and
is skipped; it never crashes Fin. Verify with `fin plugs list`.

## Development workflow

Fin loads plugs from `~/.fin/plugs` as flat `<name>.py` files, while this repo
keeps one folder per plug. Link them there once with `dev_link.py` (one
symlink per plug, so edits take effect immediately; it also replaces the old
whole-directory `~/.fin/plugs -> plugs/` symlink):

```bash
git clone <this-repo> && cd fin-plugs

# 1. Make fincli importable for your IDE and the tests (no venv):
python3 -m pip install --user -e <path to your fin-v2 checkout>

# 2. Link the plugs into ~/.fin/plugs (rerun after adding a plug):
python3 scripts/dev_link.py

# 3. Run the tests:
python3 -m pytest

# 4. After changing a plug or its README, bump its version and check it:
python3 scripts/plug_versions.py check
python3 scripts/plug_manifest.py <name>     # preview the generated docs tables
python3 scripts/publish_plugs.py --dry-run
```

## The import rule (important)

`fincli` ships as a **compiled binary** (PyInstaller/Nuitka) that embeds its own
Python interpreter, the `fincli` package, and the standard library — but **no
site-packages**. Plugs are executed by that embedded interpreter, so a plug may
import **only**:

1. `fincli.*` — the plug API (`fincli.plugs.base`, `fincli.plugs.context`,
   `fincli.core.env`, `fincli.config`), and
2. the **Python standard library**.

Never import third-party packages (`requests`, `docker`, `yaml`, …) — they do
not exist inside the binary and the plug will fail to load. Anything heavy
belongs *inside the container* the plug describes, not in the plug itself.

## The plugs

Every plug's docs page — overview, `.env` example, env vars, commands,
containers and connection details, for each published version — is on the
docs site at `/docs/plugs/<name>`, rendered from the plug's `README.md` and
generated manifest. In short:

| Plug | Type | Summary |
| ---- | ---- | ------- |
| `laravel` | APP | Laravel/PHP runtime (`sharanvelu/laravel-php`) with artisan/composer/tinker/migrate/queue commands. |
| `django` | APP | Django on `python:<ver>-slim` with `manage.py runserver` and live autoreload. |
| `mysql`, `mariadb`, `postgres`, `mongodb`, `mssql` | ASSET | Shared databases (`fin_<service>`, credentials `fin`/`password`). |
| `redis`, `memcached` | ASSET | Shared caches. |
| `meilisearch`, `opensearch`, `opensearch-dashboards` | ASSET | Search engines and the OpenSearch web UI. |
| `minio`, `silo` | ASSET | S3-compatible object storage (silo is the maintained MinIO fork). |
| `mailpit`, `sqs`, `dynamodb` | ASSET | Mail catcher, SQS-compatible queue (ElasticMQ), DynamoDB Local. |

## Writing a plug

See [AGENTS.md](AGENTS.md) for the step-by-step guide and
[DESIGN.md](DESIGN.md) for how plugs integrate with the tool. In short: create
`plugs/<name>/<name>.py` (lowercase, equal to the class's declared `name`),
subclass `FinPlug`, declare your env contract with `env_spec()`, return
`ContainerSpec`s from `primary_spec()` / `asset_specs()`, delegate command
handlers to `ctx.exec(...)`, and write `plugs/<name>/README.md`. Describe,
never act.
