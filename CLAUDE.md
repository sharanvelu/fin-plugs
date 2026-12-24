# CLAUDE.md

This repo is the **plug library** for Fin (`fincli`), the plugin-driven CLI
that manages local-development Docker containers (tool source: the sibling
`fin-v2` repo). Plugs are **declarative** classes subclassing `FinPlug`: they
describe containers (`ContainerSpec`) and contribute commands (`PlugCommand`),
and Fin's orchestrator acts on their behalf. This repo holds only plug source —
one folder per plug, `plugs/<name>/` with `<name>.py` and its docs
`README.md` — plus scripts and tests: no packaging, no dependencies.

## Most important conventions

- **Plugs import ONLY `fincli.*` and the Python standard library.** The tool
  ships as a compiled binary with its own interpreter and stdlib but no
  site-packages — a third-party import in a plug fails to load at runtime.
  Heavy deps live inside the container the plug describes.
- **Plugs are declarative.** Never import `docker`, never call
  `run_container`, never shell out to the docker CLI. Handlers act only via
  `ctx.exec(...)` (`PlugContext`) inside the primary container.
- **One folder per plug: `plugs/<name>/<name>.py` + `plugs/<name>/README.md`,
  nothing else.** One `FinPlug` subclass per file, imported by file path; a
  broken plug warns and is skipped. Folder and filename are lowercase and
  MUST equal the plug's declared `name` (the registry name, so renaming is a
  breaking change). The type (APP/ASSET/GLOBAL) is declared in-class via
  `plug_type`. Fin installs the same shape: `~/.fin/plugs/<name>/<name>.py`
  + `README.md` (only `<name>.py` is loaded).
- **The README is the plug's docs page** on the docs site
  (`/docs/plugs/<name>`): frontmatter `title` + `summary`, then Markdown prose
  (overview, usage `.env`, connection, callouts). Never hand-write env vars,
  commands or containers there — `scripts/plug_manifest.py` generates them
  from the plug. No raw HTML (placeholders like `<name>` go in backticks).
  The README also ships to users' machines with the plug: `fin plugs info`
  shows it offline, with tables built from the installed plug.
- **Assets are shared fixed-name containers** (`fin_mysql`, `fin_redis`, …)
  with credentials from `Config.ASSET_*` (`fin`/`password`) — never hardcoded.
- **Declare env contracts with `env_spec()`** (`EnvSpec`/`EnvVar`); `fin up`
  validates and reports every problem at once.
- **Interactive commands** (shells, REPLs, prompting artisan/manage.py
  subcommands) pass `interactive=True` to `ctx.exec`; one-shots don't.
- **The plug registry is the only distribution.** Every push to master
  publishes each plug's current version — file, README and generated
  manifest — to it (`scripts/publish_plugs.py`, idempotent; the registry
  lives in the sibling `fin-site` repo, see its `REGISTRY.md`). Published
  versions are immutable, **docs included**: a change to `<name>.py` or
  `README.md` needs a new version (a `-N` revision if the image is
  unchanged). `python3 scripts/plug_versions.py check` enforces it against
  the registry on PRs (Plugs Gate). There is no `catalog.json`, no GitHub
  release and no git tag any more.

## Setup / test / run

```bash
python3 -m pip install --user -e <path to your fin-v2 checkout>   # make fincli importable (no venv)
python3 -m pytest                                                  # run the test suite
python3 scripts/plug_versions.py check                             # version scheme + registry immutability
python3 scripts/plug_manifest.py <name>                            # the generated docs tables
python3 scripts/dev_link.py                                        # link plug folders into ~/.fin/plugs
```

Fin loads plugs at runtime from `~/.fin/plugs/<name>/<name>.py` — the same
folder-per-plug shape as this repo — so `scripts/dev_link.py` symlinks each
folder `~/.fin/plugs/<name>` -> `plugs/<name>` (README included; rerun after
adding a plug, `--remove` drops the links). `fin plugs update`/`rollback`
refuse to write through a linked plug.

## More detail

- **[AGENTS.md](AGENTS.md)** — layout, conventions, how to add a plug, test
  fixtures, gotchas.
- **[.github/CI.md](.github/CI.md)** — the CI architecture (changes → work →
  gate per domain; only gates are required checks) and the publish flow.
- **[DESIGN.md](DESIGN.md)** — how plugs integrate with fincli: the declarative
  contract, the file-path loader, the compiled-binary model and import rule,
  registry distribution, docs + manifest, versioning, `install_certs`, the
  env-spec pattern.
- **[README.md](README.md)** — what this repo is, distribution via the
  registry, versions, per-plug summaries.
