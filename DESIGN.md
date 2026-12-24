# fin-plugs — Design

How the plugs in this repo integrate with the `fincli` tool. This is the
plug-side companion to `fin-v2/DESIGN.md` (the tool's architecture deep-dive);
file references below point into the sibling `fin-v2` repo.

---

## 1. The two-repo model: compiled tool, plain-text plugs

`fincli` ships as a **compiled binary** (PyInstaller/Nuitka). The binary embeds
its own Python interpreter, the `fincli` package, and the standard library —
and nothing else: **no site-packages**. Plugs are deliberately *not* compiled
in. They live as ordinary `.py` files under `~/.fin/plugs` (one folder per
plug, `<name>/<name>.py` + `README.md`) and are imported at runtime by the
binary's embedded interpreter.

```
┌──────────────────────────────┐        ┌──────────────────────────────┐
│  fin binary (immutable)      │        │  ~/.fin/plugs (writable)     │
│  ├─ embedded Python + stdlib │  file- │  ├─ laravel/laravel.py       │
│  ├─ fincli package           │  path  │  │  └─ README.md  (docs)     │
│  └─ NO site-packages         │ import │  ├─ mysql/mysql.py  + README │
│                              │ ─────► │  └─ …one folder per plug     │
└──────────────────────────────┘        └──────────────────────────────┘
```

**Why.** The tool stays a single immutable artifact that can be updated
atomically, while plugs remain user-serviceable text: installable by fetching
a single file (plus its README), editable in place, hackable without a toolchain. This repo is
that writable half.

**Distribution — the plug registry.** Plugs are distributed by a plug
registry hosted inside the docs site (the `fin-site` repo; design in its
`REGISTRY.md`): metadata in NeonDB, files in Neon Object Storage. This repo
is only the *source*; the registry is the only distribution channel (the
earlier raw-GitHub-URL install contract, `catalog.json`, the GitHub catalog
releases and the `<plug>/<version>` git tags are retired).

```
plugs/<name>/<name>.py  ─┐
plugs/<name>/README.md  ─┼─ publish_plugs.py (push to master) ─► POST /api/v1/plugs/<name>/versions
plug_manifest.py ────────┘     file + docs (README.md) + manifest (manifest.json)
fin plugs search|install|update ─► GET /api/v1/plugs/…  (…/versions/<v>/source)
docs site /docs/plugs/<name>[/<version>] ─► the version's README + manifest
```

On every push to master, `scripts/publish_plugs.py` uploads each plug's
current version (name, version, type, description, commands, the file, its
README and its generated manifest) to the private API, authenticated with an
API client created in the site's admin panel. Re-publishing an identical
version is a no-op; a changed file or README under a published version, or a
lower version, is rejected (`409`). Editors can **yank** a version: it leaves
search and `latest`, but an exact `--version` install still resolves it.

**One folder per plug.** Every plug is a lowercase folder `plugs/<name>/`
holding `<name>.py` — whose class declares `name = "<name>"` — and
`README.md`. The registry stores and serves the file as `<name>.py` and the
README as the version's docs, and Fin installs both in the same shape,
`~/.fin/plugs/<name>/<name>.py` + `README.md`. Renaming a plug is a breaking
change (it is the registry name). A
plug's type is declared in-class (`plug_type`); the layout carries no type
information.

**Docs live with the plug, versioned with it.** `README.md` is the plug's
page on the docs site: a frontmatter (`title`, `summary`) and Markdown prose.
The structured facts — env vars (`env_spec()`), commands, containers (image,
ports, volumes) — are not written by hand: `scripts/plug_manifest.py` loads
the plug through fincli and serializes them to `manifest.json` (schema 1,
deterministic, home and project paths made portable as `~` and `<project>`),
and the site renders them as tables. Both are stored per version, so
`/docs/plugs/<name>/<version>` shows exactly the docs that version shipped
with. The manifest is derived from the file, so the registry compares only
the file and the README when deciding whether a re-publish is identical; the
manifest stored at first publish stays.

**The README ships with the plug.** `fin plugs install`/`update`/`rollback`
write the version's README into the plug's folder next to the file (a
registry install fetches it from the version's docs, best effort; `update`
archives the replaced README with the replaced file in `~/.fin/plug-history`,
so `rollback` restores both offline). `fin plugs info <name>` shows the
installed version's docs offline — the folder's README, plus env vars /
commands / containers tables built from the installed plug itself, the same
facts the manifest holds; other versions (`--version=X`) and plugs not
installed come from the registry (README + published manifest), and a README
missing on disk is fetched once and saved. So the README is read in the
terminal as well as on the site: keep it self-contained.

**The version scheme.** An ASSET plug's version **is its image's version**,
and its image must be pinned to an exact tag: `redis:8.12.2-alpine` →
`8.12.2`, `postgres:19.0-alpine` → `19.0`, `getmeili/meilisearch:v1.60.2` →
`1.60.2`. Non-semver tags map to numbers: date releases
(`RELEASE.2026-12-07T07-00-00Z`) → `2026.12.7`; SQL Server's
`2025-CU11-GDR1-ubuntu-24.04` → `2025.11.1` (year.CU.GDR). A change to the plug
— code or README — that keeps its image adds a revision (`8.12.2` →
`8.12.2-1` → `8.12.2-2`); a new image starts plain again. APP plugs whose
image comes from the project's `.env` (laravel, django) keep their own semver
(`1.0.0`, `1.1.0`, …), as does `minio` for now (`IMAGE_RULE_EXEMPT` in
`plug_versions.py`: MinIO no longer publishes public images, so there is no
exact tag to pin). Versions compare numerically: `8.12.2` < `8.12.2-1` <
`8.12.3`.

`scripts/plug_versions.py check` runs on every PR (`plugs.yml`, the Plugs
Gate). It enforces the scheme (an ASSET plug whose image isn't an exact pin,
or whose version doesn't match it, fails) and immutability against the
registry's public API: when the current version is published, the working
tree's `<name>.py` and `README.md` must match its `sha256` / `docs_sha256`,
otherwise the change needs a new version; when it isn't, it must be above the
plug's `latest_version`. So the registry's `409` on master is a backstop the
PR check normally pre-empts.

Older majors are published once, by hand, with `scripts/backfill_plugs.py`
(e.g. `postgres` 16.16, 17.12 and 18.7 next to 19.0). It renders each from
the plug at a pinned commit with the major's newest image, checks it loads
and that its mounts match the image's declared `VOLUME`s and data directory
(read from the registry, nothing pulled; Postgres <= 17 keeps data in
`/var/lib/postgresql/data`, 18+ in `/var/lib/postgresql`), then uploads it
with `backfill=true`. The registry accepts it below the newest version but
never lets it become `latest`. Backfilled lines were published without docs;
their docs pages fall back to the nearest newer version's docs.

**The consequence — the import rule.** Because the embedded interpreter has no
site-packages, a plug may import only:

1. `fincli.*` — the plug API surface (below), and
2. the Python **standard library**.

A third-party import (`requests`, `yaml`, `docker`, …) may work on a dev
machine where those packages happen to be installed, and then fail inside the
shipped binary — the loader logs a warning and drops the plug. Anything heavy
belongs *inside the container the plug describes* (apt/pip steps in the
container's startup command, as the django plug does), never in the plug
process.

## 2. The declarative contract

A plug **describes**; it never **acts**. It returns data — `ContainerSpec`s
and `PlugCommand`s — and Fin's orchestrator (`fin-v2/fincli/core/orchestrator.py`),
the only code path that mutates the Docker daemon, acts on its behalf. A plug
never imports `docker`, never calls `run_container`, never shells out to the
docker CLI. This gives one audited Docker path: labels (`FIN_MANAGED`,
`FIN_TYPE`, …), the `fin` network, naming, and Traefik routing are applied
uniformly no matter which plug described the container — a plug *cannot*
forget a label or escape teardown. It also keeps plugs pure functions over
data: trivially testable with no daemon, which is exactly what `tests/` does.

## 3. The API surface (`fin-v2/fincli/plugs/base.py`, `context.py`, `core/env.py`)

### `FinPlug` — identity + the four overridables

```python
class MyPlug(FinPlug):
    name = "myplug"           # unique; MUST equal the filename (plugs/myplug.py)
    version = "1.0.0"
    plug_type = PlugType.APP  # APP | ASSET | GLOBAL
    description = "…"

    def env_spec(self) -> EnvSpec: ...                        # env contract
    def primary_spec(self, env) -> ContainerSpec | None: ...  # APP plugs
    def asset_specs(self, env) -> list[ContainerSpec]: ...    # ASSET plugs
    def commands(self) -> Mapping[str, PlugCommand]: ...      # sub-commands
```

`setup()` is an optional post-instantiation hook (cheap init only, no Docker).
`env` is a `ProjectEnv`: the project's `.env` merged with process env
(`FIN_*`/`DB_*`/`REDIS_*` win), plus helpers (`get`, `require`,
`project_name`).

### `ContainerSpec` — one container, described

Key fields (see `base.py` for all): `service` (the `FIN_SERVICE` label),
`image`, `environment`, `ports` (`PortMapping(container, host=None)` — `None`
lets Docker pick; Traefik routes), `volumes` (`VolumeMount(host, container)`;
a named volume as `host` makes a persistent Docker volume), `command`,
`web_exposed` + `web_port` (opts into Traefik routing by `FIN_SITE`),
`workdir_mount` (where `fin up` bind-mounts the project dir for primaries),
`container_name` (fixed shared name — assets) vs `name_suffix`
(`<project>-<suffix>` — primaries), and `extra` (raw kwargs forwarded to
`containers.run`).

**`install_certs` (opt-in).** Setting `install_certs=True` makes every
`fin up` copy the user's CA certs (`~/.fin/certs/*.{pem,crt}`) into the
container and refresh its trust store. Defaults target Debian-family images
(`cert_dir="/usr/local/share/ca-certificates"`,
`cert_update_cmd=["update-ca-certificates"]`); override both for other
families (RHEL: `/etc/pki/ca-trust/source/anchors` +
`["update-ca-trust", "extract"]`). Best-effort and idempotent — a cert problem
never fails the up. The laravel plug opts in; see `plugs/laravel.py`.

### `PlugCommand` + `PlugContext` — how commands execute

`commands()` maps a name to `PlugCommand(name, handler, help, aliases)`. A
handler is `(ctx: PlugContext, args: list[str]) -> int` and delegates every
action to `ctx.exec(cmd, workdir=…, interactive=…)`, which execs inside the
project's *primary* container (warns and returns 1 if it isn't running).

`interactive=True` attaches local stdin to a container TTY — required for
anything the user types into: shells, REPLs (`tinker`, `python`), and
prompting commands (`artisan vendor:publish`, `manage.py createsuperuser`,
composer). It transparently falls back to streaming when there is no TTY, so
wrapping prompt-capable one-shots interactively is safe in CI. Genuinely
non-interactive helpers (`phpunit`, `php -v`) stay `interactive=False`.

Command resolution when the user types `fin <cmd>`: **reserved** (system
commands, never shadowed) → the `FIN_APP` plug → each `FIN_PLUGS` plug in
order → `GLOBAL` plugs; first name-or-alias match wins
(`fin-v2/fincli/resolver.py`).

### `EnvSpec` / `EnvVar` — the env-contract pattern

Every configurable plug declares its variables once, declaratively:

```python
def env_spec(self) -> EnvSpec:
    return EnvSpec.of([
        EnvVar("FIN_SITE", required=True, description="hostname served at"),
        EnvVar("FIN_PHP_VERSION", default="latest"),
        EnvVar("FIN_COMPOSER_VERSION", choices=("1", "2"), default="2"),
        EnvVar("FIN_DJANGO_PORT", value_type=int, default="8000"),
    ])
```

`fin up` runs `plug.env_spec().validate(env)` and raises **one** error listing
every failing variable, so a misconfigured `.env` is fixed in a single pass.
Inside `primary_spec` the plugs still read defensively
(`env.get("X", default) or default`) because an empty string in `.env` is not
`None`, and they degrade rather than crash on junk (see the django plug's
`_safe_port`).

## 4. The loader: file-path imports over plug folders

`fin-v2/fincli/plugs/loader.py` loads plugs from
`Config.PLUGS_DIR = ~/.fin/plugs` (moves with `FIN_DATA_DIR`). That
directory mirrors this repo — one folder per installed plug,
`<name>/<name>.py` + `README.md` (`scripts/dev_link.py` symlinks this repo's
`plugs/<name>` folders there for development). Only `<name>/<name>.py` is
loaded; the README and anything else in the folder (`__pycache__`) are never
imported, and a folder without its `<name>.py` warns and is skipped. For each
plug file the loader:

1. imports it **by file path**
   (`importlib.util.spec_from_file_location`) under a synthetic
   `fin_plug_*` module name — plugs are not on `sys.path` and cannot be
   imported by package name;
2. picks the single class subclassing `FinPlug` *defined in that module*
   (imported classes are ignored — importing `FinPlug` itself doesn't count);
3. instantiates it and calls `setup()`. The instance's declared `plug_type`
   is authoritative — nothing about the file's location implies a type.

Any failure at any step logs a warning and skips that plug — one broken plug
never crashes Fin. Entries starting with `.` or `_` are ignored (so
`__pycache__/` is harmless). The SQLite registry (`~/.fin/registry.db`) is
only a cache over the plug files, re-synced by `fin plugs list` — the files
are the source of truth.

**Layout history.** Earlier Fin releases discovered plugs under legacy
`App/`/`Asset/`/`Global/` type directories, then (from fin v0.1.4) as flat
`<name>.py` files. A flat `<name>.py` still found in `PLUGS_DIR` is moved into
its folder the first time the loader sees it; a flat symlink to a checkout's
`<name>/<name>.py` (an old `dev_link.py` link) becomes a symlink to that
checkout folder, so its README comes along. `fin plugs update`/`rollback`
refuse to write through a linked folder or file, and `uninstall` removes only
the link for a dev-linked plug.

`fin plugs install <git-url>` follows the same shape: the repo must contain
exactly one plug folder — `<name>/<name>.py` at its root or
`plugs/<name>/<name>.py` — with folder, file and declared `name` equal; flat
`<name>.py` repos are rejected.

The tests and the scripts (`plug_manifest.py`, `publish_plugs.py`,
`plug_versions.py`, `backfill_plugs.py`) load each file through the loader's
single-file entry point (`load_plug_file`); the tests keep a small fallback
shim for the older `load_plug_dir` API so they still run against an older
fincli.

## 5. App vs Asset in practice

**APP plugs** (laravel, django) describe the per-project primary container:
`service="web"`, `web_exposed=True` + `web_port` for Traefik routing by
`FIN_SITE`, `workdir_mount` telling `fin up` where to bind-mount the project,
host port `None` (Traefik routes; no port juggling), and the developer command
set. Both declare an optional `FIN_DOCKER_IMAGE` in their `env_spec()` that
replaces the default image wholesale (`sharanvelu/laravel-php:<ver>` /
`python:<ver>-slim`). Laravel additionally bind-mounts the host's `~/.composer` to
`/root/.composer`, sharing the composer cache/config across every project and
container. The two bundled apps show the two config-injection styles: Laravel reads
the mounted `.env` file itself, so its spec forwards almost nothing; Django
reads `os.environ`, so its spec forwards the project env into the container —
minus `_FIN_CONTROL_VARS`, an explicit list of the plug's own steering
variables (not a blanket `FIN_*` prefix strip: a `FIN_*` var not on the list
is forwarded like any other project var), with `FIN_APT_PACKAGES` deliberately
re-added afterwards because the startup command expands `${FIN_APT_PACKAGES}`.

**ASSET plugs** (mysql, postgres, redis, minio) describe machine-wide shared
services: a **fixed** `container_name` (`fin_mysql`, …) so every project hits
the same instance, published host ports for host-side tooling, persistent
storage, and credentials from `Config.ASSET_USERNAME`/`ASSET_PASSWORD`/
`ASSET_DEFAULT_DATABASE` (fixed `fin`/`password`/`fin` — throwaway local-dev
values by design; `fin up` auto-creates each project's `DB_DATABASE` inside
the shared engine). Assets are isolated by database, not by container.

Assets can opt into Traefik routing too: a spec that sets `web_exposed=True`
+ `web_port` is routed at the hostname in its `environment["FIN_ASSET_SITE"]`,
falling back to `<service>.localhost` when the spec doesn't set one. The minio
plug uses the fallback — `web_port=9001` and no `FIN_ASSET_SITE` — so its web
console is reachable both on its published host port `:9001` and at
`http://minio.localhost` via Traefik (the S3 API is published on host
`:9000`). Plug authors who want a different hostname set `FIN_ASSET_SITE` in
the spec's `environment`.

Storage differs per asset: mysql, postgres, and redis persist into **named
Docker volumes** (`fin_asset_mysql`, `fin_asset_postgres`, `fin_asset_redis`),
while minio deliberately **bind-mounts the host path** `~/Documents/minio/data`
so stored objects are browsable in Finder — unlike the named volumes, its data
lives outside Docker's storage and survives `docker volume` cleanup. (Host
bind mounts aren't unique to minio — the laravel APP plug bind-mounts the
host's `~/.composer` too; minio is just the only *asset* that stores its data
this way.)

**GLOBAL plugs** contribute project-independent commands; there are none yet.

## 6. Testing model

`tests/test_bundled_plugs.py` exercises the **real** plugs in this repo by
loading each `plugs/<name>/<name>.py` through the real loader's single-file path
(`load_plug_file`) — so the tests cover the class contract, env specs,
container specs, and command wiring exactly as `fin up` would see them. Because plugs are declarative, no Docker daemon is involved: handler
tests substitute a `FakeCtx` recording `ctx.exec` calls and assert the exact
command, workdir, and interactivity delegated. Autouse fixtures in
`tests/conftest.py` (mirrored from `fin-v2/tests/conftest.py`) re-point
`Config.DATA_DIR`/`CONFIG_FILE`/`REGISTRY_DB` at per-test tmp dirs and reset
the `DockerService` singleton, keeping the suite hermetic.
