# AGENTS.md — working in the fin-plugs repo

Guide for AI coding agents. Read [DESIGN.md](DESIGN.md) for how plugs integrate
with the `fincli` tool, and [README.md](README.md) for user-facing behaviour.
The tool itself lives in a sibling repo (`fin-v2`); its `AGENTS.md`/`DESIGN.md`
cover the core.

## What this repo is

The plug library for Fin (`fincli`) — the plugin-driven CLI that runs local-dev
Docker containers. Every plug is a **declarative** Python class: it describes
containers (`ContainerSpec`) and contributes commands (`PlugCommand`), and Fin
acts on its behalf. This repo holds ONLY plug source plus its tests; there is
no packaging, no dependencies, and nothing to build.

## Project layout

```
plugs/                    every plug — ONE lowercase folder per plug
  laravel/
    laravel.py            LaravelPlug (APP) — PHP image, artisan/composer/tinker/… commands
    README.md             its docs: frontmatter (title, summary) + Markdown prose
  django/                 DjangoPlug (APP) — python-slim + runserver, manage/migrate/shell/…
  mysql/ postgres/ redis/ mariadb/ mongodb/ mssql/ …   ASSET plugs, one shared fin_<service> each
scripts/plug_versions.py  version scheme + immutability against the registry: check [--offline]
scripts/plug_manifest.py  generates a plug's manifest.json (env, commands, containers)
scripts/publish_plugs.py  uploads every plug's current version + docs to the registry (CI, on master)
scripts/backfill_plugs.py publishes older major image lines (backfill=true), after a mount check
scripts/dev_link.py       links each plugs/<name>/ folder into ~/.fin/plugs for development
tests/
  conftest.py             hermetic fixtures (isolate ~/.fin, fake docker objects)
  test_bundled_plugs.py   loads the REAL plugs above and checks their contracts
  test_plug_contracts.py  repo-wide invariants (imports, layout, identity, README checks)
  test_plug_versions.py   version scheme (image -> version), the registry immutability check
  test_plug_manifest.py   manifest generation (portable paths, deterministic output)
  test_publish_plugs.py   publish_plugs.py request building, docs checks, results (no network)
  test_backfill_plugs.py  backfill rendering, version/image pins and mount rules (no network)
  test_dev_link.py        the development links
```

The folder name **is** the plug name: `plugs/<name>/` holds exactly
`<name>.py` (declaring `name = "<name>"`) and `README.md`. The registry
publishes the file as `<name>.py` (with the README as the version's docs) and
`fin plugs install <name>` installs both in the same shape,
`~/.fin/plugs/<name>/<name>.py` + `README.md`, so renaming a plug is a
breaking change. A plug's
type (APP/ASSET/GLOBAL) is declared in-class via `plug_type`; the layout
carries no type information.

**Docs live with the plug.** `README.md` is the plug's page on the docs site
(`/docs/plugs/<name>`): a frontmatter with `title` and `summary`, then
Markdown prose (overview, usage `.env` example, connection details,
callouts). Do **not** write env vars, commands or containers in it: those
come from `manifest.json`, which `scripts/plug_manifest.py` generates from the
plug itself at publish time and the site renders as tables. The site renders
a Markdown subset as text only (`##`/`###` headings, paragraphs, bold, inline
code, http(s)/relative links, `-` lists, fenced code with an optional
`filename=…`, pipe tables, `> [!NOTE|TIP|WARNING] Title` callouts); raw HTML
is rejected, so put placeholders like `<name>` in backticks.

The README also **ships to users' machines**: install/update/rollback write
it next to the plug file, and `fin plugs info <name>` shows it offline in the
terminal (tables built from the installed plug), so it must read well
without the site around it.

At runtime plugs load from `Config.PLUGS_DIR`, fixed at `~/.fin/plugs` (moves
with `FIN_DATA_DIR`) — see `fin-v2/fincli/config.py`. It mirrors this repo:
one folder per plug, and the loader imports only `<name>/<name>.py` (the
README is never imported; a flat `<name>.py` from an older Fin is moved into
its folder on first load). For development link the plug folders there with
`python3 scripts/dev_link.py` (one folder symlink per plug,
`~/.fin/plugs/<name>` -> `plugs/<name>`, README included; it replaces older
flat file links and the old whole-directory `~/.fin/plugs -> plugs/` symlink,
leaves installed plug folders alone unless `--force`, and `--remove` drops
the links). `fin plugs update`/`rollback` refuse to write through a linked
plug, so the checkout is never overwritten.

## Conventions (do not violate)

- **Plugs import ONLY `fincli.*` and the Python standard library.** `fincli`
  ships as a compiled binary embedding its own interpreter + stdlib but **no
  site-packages**; plugs run as plain `.py` files under that interpreter, so a
  third-party import fails to load at runtime even if it works on your machine.
  Heavy dependencies belong inside the container the plug describes.
- **Plugs are declarative.** Return `ContainerSpec`/`PlugCommand`; never import
  `docker`, never call `run_container`, never `subprocess` the docker CLI. The
  only way a plug executes anything is `ctx.exec(...)` (`PlugContext`), which
  runs inside the project's primary container via Fin's audited Docker path.
- **One `FinPlug` subclass per file, folder == filename == declared `name`.**
  The loader imports each `<name>.py` by file path and picks the single class
  subclassing `FinPlug` that is *defined in that module* (imported classes are
  ignored). Set `name` (lowercase, equal to the folder and file name — it is
  the registry name), `version`, `plug_type`, `description`.
- **Versions are immutable, docs included.** A published version's `<name>.py`
  and `README.md` never change in the registry; changing either needs a new
  version (see step 8 below).
- **Terminal output goes through `fincli.ui.console`** (`error`, `warning`, …).
  Never call bare `print()` in a plug. Import it locally inside the handler
  (see `_make` in the laravel plug) to keep module import light.
- **Assets use fixed names and Config credentials.** Shared containers are
  `fin_<service>` with `container_name` set explicitly; credentials come from
  `Config.ASSET_USERNAME` / `ASSET_PASSWORD` / `ASSET_DEFAULT_DATABASE`
  (fixed `fin`/`password`/`fin`) — never hardcode them in the plug.
- Modules use `from __future__ import annotations`.

## How to add a plug

1. Create `plugs/<name>/<name>.py` (lowercase) with one class subclassing
   `FinPlug` (`name` — must equal the folder and filename, `version`,
   `plug_type`, `description`).
2. APP plugs implement `primary_spec(env) -> ContainerSpec` (set `service="web"`,
   `web_exposed`/`web_port` for Traefik routing, `workdir_mount` for the project
   bind mount). ASSET plugs implement `asset_specs(env) -> list[ContainerSpec]`
   with a fixed `container_name`.
3. Declare env requirements with `env_spec()` returning an `EnvSpec` of
   `EnvVar`s (`required`, `choices`, `value_type`, `default`, `description`).
   `fin up` validates it and reports *all* problems at once.
4. Add `commands()` returning `{name: PlugCommand(name, handler, help, aliases)}`.
   Handlers take `(ctx: PlugContext, args: list[str])`, return an exit code, and
   delegate via `ctx.exec([...], workdir=..., interactive=...)`. Set
   `interactive=True` for anything the user types into (shells, REPLs, prompting
   commands); it falls back to streaming when there's no TTY, so CI is safe.
5. To trust the user's CA certs (`~/.fin/certs`), set `install_certs=True` on
   the `ContainerSpec` (Debian defaults; override `cert_dir`/`cert_update_cmd`
   for other bases — RHEL: `/etc/pki/ca-trust/source/anchors` +
   `["update-ca-trust", "extract"]`).
6. Add tests in `tests/test_bundled_plugs.py` (load via its `load_plug` helper,
   assert the env spec, the container spec fields, and each handler's
   `ctx.exec` delegation with the `FakeCtx` recorder) and run the suite.
7. Write `plugs/<name>/README.md`: frontmatter `title` + `summary`, then an
   `## Overview`, a `## Usage` with a `dotenv filename=.env` example, and
   (assets) a `## Connecting` table — see any existing plug. Preview the
   generated tables with `python3 scripts/plug_manifest.py <name>`. The
   contract tests run the registry's README checks.
8. **Versions follow the image.** An ASSET plug pins an exact image tag and its
   `version` is that image's version (`redis:8.12.2-alpine` → `8.12.2`; date
   releases → `YYYY.M.D`; SQL Server `2025-CU11-GDR1-…` → `2025.11.1`). Changing
   a plug without changing its image adds a revision (`8.12.2-1`). APP plugs
   with a `.env`-chosen image keep their own semver, as does `minio` (exempt in
   `IMAGE_RULE_EXEMPT`: MinIO no longer publishes pullable images). A
   README-only change is a plug change too (a revision). Every version is
   immutable in the plug registry (hosted by the `fin-site` repo):
   `python3 scripts/plug_versions.py check` (the Plugs Gate) fails on an
   unpinned image, a version that doesn't match it, a published version whose
   `<name>.py` or `README.md` changed, or a version going down — it reads the
   registry's public API (`--offline` skips that part). On master CI publishes
   the new version with its docs (`scripts/publish_plugs.py`).

## Running tests

```bash
# one-time: make fincli importable (no venv; Fin is a --user install)
python3 -m pip install --user -e <path to your fin-v2 checkout>

python3 -m pytest                     # full suite
python3 -m pytest -k django           # focused run
```

The suite loads the **real** plugs in this repo (each `plugs/<name>/<name>.py` loaded
directly through the loader's single-file path, `load_plug_file`) but is
otherwise hermetic: an autouse fixture
re-points `Config.DATA_DIR`/`CONFIG_FILE`/`REGISTRY_DB` at a per-test tmp dir
and another clears the `DockerService` singleton, so no test can touch a real
Docker daemon or the developer's `~/.fin`.

CI follows the fin repo's **changes → work → gate** architecture — see
[`.github/CI.md`](.github/CI.md) for the full picture. Per-domain PR
workflows, each with a path filter and a single required gate check:
**Tests Gate** (`tests.yml`: pytest across Python 3.11–3.13, the plug
contracts as their own named job, and a `fin plugs list` smoke run),
**Code Style Gate** (`code-style.yml`: `ruff check` + `ruff format --check`,
check-only), **Plugs Gate** (`plugs.yml`: `scripts/plug_versions.py check`
— an unpinned image, a version that doesn't match its image, a published
version whose file or README changed, or a lowered version fails it),
and **Static Analysis Gate** (`static-code-analyze.yml`: actionlint + zizmor
when `.github/**` changes), plus `pr-title.yml` and `dependency-review.yml`.
The toolchain (pytest/ruff versions) comes from `sharanvelu/fin`'s dev extra
via the shared `.github/actions/setup` action — this repo pins no QA tools of
its own. On pushes to `master`, `publish.yml` publishes every plug's current
version — file, README and generated manifest — to the plug registry
(`scripts/publish_plugs.py`, idempotent). There are no GitHub releases, tags
or `catalog.json` any more: the registry is the only distribution. Run the
contract checks locally with `python3 -m pytest tests/test_plug_contracts.py`
and the style checks with `ruff check plugs scripts tests` +
`ruff format --check plugs scripts tests`.

## Gotchas

- **The loader imports by file path, not module name.** Each plug becomes a
  synthetic `fin_plug_*` module; imports of anything but `fincli.*`/stdlib
  won't resolve. Entries starting with `.` or `_` are skipped (which is why
  stray `__pycache__/` dirs are harmless).
- **A broken plug is silently-ish skipped.** Import errors, a missing `FinPlug`
  subclass, or a failing `setup()` log a warning and the plug is dropped — a
  "missing" plug in `fin plugs list` usually means an import error, not a
  discovery problem. A third-party import is the classic cause.
- **Folder, filename and `name` attribute.** They MUST be identical
  (lowercase) — the contract tests enforce the match. The declared
  `plug_type` is the plug's type; nothing about the path implies it.
- **The README is published byte-for-byte.** Any edit — even whitespace —
  changes its sha256 and needs a new plug version once the current one is
  published; batch docs fixes with the next real change where you can.
- **`Config` paths are resolved at import time.** Tests must
  `monkeypatch.setattr(Config, "PLUGS_DIR", ...)` — setting `FIN_DATA_DIR`
  after `fincli.config` is imported has no effect.
- **`env.get(...)` returns what's in the `.env`, including empty strings** —
  follow the existing `env.get("X", default) or default` pattern when an empty
  value should fall back.
- **Don't forward Fin control vars into app containers.** See the django plug's
  `_FIN_CONTROL_VARS` strip — an explicit list of the plug's own steering
  variables, **not** a blanket `FIN_*` prefix filter: any `FIN_*` var not on
  the list (`FIN_PHP_VERSION`, `FIN_COMPOSER_VERSION`, …) is forwarded with the rest
  of the project env, and django deliberately re-adds `FIN_APT_PACKAGES`
  because its startup command expands `${FIN_APT_PACKAGES}`. When you add a
  steering var to a plug, add it to that plug's strip list.
- **`fin plugs list` writes the real registry.** It re-syncs
  `~/.fin/registry.db` from disk; that's expected outside tests, but never do
  it *inside* a test without the isolation fixtures.
