# CI/CD architecture

Mirrors the [fin repo's CI architecture](https://github.com/sharanvelu/fin)
(`fin-v2/.github/CI.md`). Every PR workflow follows the same
**changes → work → gate** pattern:

1. **`changes`** — `dorny/paths-filter` detects which domains the PR touches
   (each filter includes the workflow's own file and the shared setup action,
   so editing CI re-runs CI). On `workflow_dispatch` all outputs are forced to
   `'true'`.
2. **Work jobs** — path-gated with `if: needs.changes.outputs.<domain> == 'true'`;
   PRs that don't touch a domain skip its jobs entirely.
3. **`gate`** — runs `if: always()` and fails iff any needed job failed or was
   cancelled. **Only the gate is a required check** — a skipped work job can
   therefore never wedge a PR, and the required-check list stays stable as work
   jobs are added or renamed.

## Required status checks (branch ruleset on `master`)

| Check                  | Workflow                  | What it runs                                                        |
| ---------------------- | ------------------------- | ------------------------------------------------------------------- |
| `Tests Gate`           | `tests.yml`               | pytest (py 3.11–3.13); plug-contract checks; `fin plugs list` smoke (plug folders copied into `$FIN_DATA_DIR/plugs/<name>/`) |
| `Code Style Gate`      | `code-style.yml`          | `ruff check` + `ruff format --check` (check-only, never rewrites)   |
| `Plugs Gate`           | `plugs.yml`               | `scripts/plug_versions.py check` — scheme + registry immutability   |
| `Static Analysis Gate` | `static-code-analyze.yml` | actionlint + zizmor when `.github/**` changes                       |
| `PR Title Lint`        | `pr-title.yml`            | Conventional Commits on the PR title (squash-merge commit message)  |
| `Dependency Review`    | `dependency-review.yml`   | blocks newly-introduced vulnerable deps (moderate+; github-actions) |

Never mark the work jobs themselves required — they are path-filtered and
legitimately skip.

Also enable in repo settings: **Allow auto-merge** (for
`dependabot-auto-merge.yml`), **squash merge** as the merge method, and the
**dependency graph** (for `dependency-review.yml`).

## The toolchain

This repo has no pyproject — plugs run under fincli, so the toolchain IS
fincli. The shared composite action
[`actions/setup`](actions/setup/action.yml) checks out `sharanvelu/fin` into
`fin-cli/` and installs `"./fin-cli[dev]"`, which brings pytest/ruff/mypy at
the tool repo's pinned versions. This repo pins no QA-tool versions of its
own, so the two repos can never disagree; ruff *rule selection* lives here in
`ruff.toml` (pinned explicitly — never ruff's floating defaults).

## Publish flow

```
pull request
  → plugs.yml (Plugs Gate): scripts/plug_versions.py check
      version scheme (asset version == pinned image)
      registry immutability via the public API: a published version's
      <name>.py and README.md unchanged; new versions only go up
push to master
  → publish.yml: scripts/publish_plugs.py
      every plug's current version → POST /api/v1/plugs/<name>/versions
      (file + README.md + generated manifest.json); identical → 200
```

- The registry is hosted by `fin-site` (see its `REGISTRY.md`). Publishing
  runs only when the repo variable `FIN_REGISTRY_URL` is set, with the
  secrets `FIN_REGISTRY_CLIENT_ID` / `FIN_REGISTRY_CLIENT_SECRET` (an API
  client from the site's admin panel, `/ap/clients`). It is idempotent; a
  `409` (a changed published version) fails the run — the Plugs Gate should
  have caught it on the PR.
- The PR check reads `FIN_REGISTRY_URL` too (default
  `https://fin.sharan.dev`), unauthenticated.
- A successful publish revalidates the docs site's plug pages, so docs go
  live without a site deploy.
- Older image lines are published by hand with `scripts/backfill_plugs.py`.

## Housekeeping

- **`cleanup-runs.yml`** — nightly cron (03:43 UTC, offset from fin's) that
  deletes completed workflow runs which are cancelled/skipped or older than
  30 days, keeping the Actions tab readable. Owner-guarded so forks don't run
  the schedule; `workflow_dispatch` allows manual runs. Never a required
  check.

## Deliberately not adopted from fin

- **mypy job** (`static-code-analyze.yml`) — this repo has no mypy config of
  its own; plugs are typed against fincli's API and the tool repo runs its own
  static analysis. The workflow keeps only the actionlint + zizmor job.
- **`codeql.yml`** — alerts-only (never a required check) and heavyweight for
  ~17 small declarative plug files already covered by the contract tests and
  zizmor; revisit if the plug library grows real logic.
- **`build-check.yml` / `tag.yml` / `build.yml`** — nothing to package here;
  the publish flow above is this repo's whole release story.

## Hardening conventions (apply to every workflow)

- `permissions: {}` at workflow level; per-job grants only.
- Third-party actions pinned to full commit SHAs (`# vX.Y.Z` comment).
- `actions/checkout` with `persist-credentials: false`.
- `timeout-minutes` on every job.
- A `concurrency` group per workflow — cancel-in-progress on PR workflows;
  NOT on `publish.yml` (never cancel a half-finished publish).
- Toolchain setup only via the shared composite action
  [`actions/setup`](actions/setup/action.yml) — one place to bump Python.
- CI is check-only: it never reformats, auto-fixes, or commits code.
