#!/usr/bin/env python3
"""Backfill older image lines of ASSET plugs into the Fin plug registry.

The registry only receives each plug's *current* version on a push to master
(``publish_plugs.py``). This script publishes the newest release of each older
major a plug moved past — e.g. ``postgres`` 16.16, 17.12 and 18.7 after
19.0 — so ``fin plugs install
postgres --version=17.12`` works.

Each backfilled file is **rendered** from the plug as it is at
``BASE_COMMIT`` (not the working tree, so the bytes never drift and a re-run
is an idempotent ``200``): the image is pinned to the major's newest release,
``version`` becomes that image's version (the ``plug_versions.py`` rule), and
``MOUNT_FIXES`` adjusts the data mount where the image keeps its data
elsewhere.

Before anything is uploaded every rendered file is **checked**:

* it loads through fincli's real loader and declares the expected name,
  version and image;
* its mounts match the image: each ``VOLUME`` the image declares is mounted
  at exactly that path (otherwise Docker puts an anonymous volume there and
  the data is lost when the container is recreated), and a data directory the
  image sets in its environment (``PGDATA``) lies inside a mount. The image
  config is read from the registry (Docker Hub / MCR) — nothing is pulled.

Uploads carry ``backfill=true``, which lets the registry accept a version
below the newest one; it never moves ``latest`` or the plug's metadata.

Usage:
    python3 scripts/backfill_plugs.py list [name ...]        # the plan
    python3 scripts/backfill_plugs.py check [name ...]       # render + load + mount check
    python3 scripts/backfill_plugs.py render DIR [name ...]  # write the files for review
    FIN_REGISTRY_URL=… FIN_REGISTRY_CLIENT_ID=… FIN_REGISTRY_CLIENT_SECRET=… \\
        python3 scripts/backfill_plugs.py publish [name ...] # check, then upload

Standard library only (plus fincli for the loader).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plug_versions  # noqa: E402
import publish_plugs  # noqa: E402

REPO_ROOT = plug_versions.REPO_ROOT

#: Plug sources are rendered from this commit (master after the image-pinned
#: versions landed), so a backfilled version's bytes are reproducible.
BASE_COMMIT = "fed48cf16778b40e6f7da18c58942bdda470e8a8"

#: Per plug, the newest release of every older major image line, oldest
#: first. The current major is published by publish_plugs.py, not here.
#: meilisearch (v1.x) and silo (2026 date releases) have no older major.
BACKFILL: dict[str, list[str]] = {
    "postgres": [
        "postgres:16.16-alpine",
        "postgres:17.12-alpine",
        "postgres:18.7-alpine",
    ],
    "mysql": ["mysql:8.4.13"],
    "redis": ["redis:7.4.12-alpine"],
    "mariadb": ["mariadb:11.8.10"],
    "mongodb": ["mongo:7.0.50", "mongo:8.3.18"],
    "mssql": ["mcr.microsoft.com/mssql/server:2022-CU28-GDR1-ubuntu-22.04"],
}

_POSTGRES_18_MOUNT = """\
                # Postgres 18+ images keep data in a major-versioned subdirectory
                # (PGDATA=/var/lib/postgresql/<major>/docker) and refuse to start
                # with a volume on the old /var/lib/postgresql/data path, so the
                # volume is mounted at the parent directory.
                volumes=[
                    VolumeMount(
                        host="fin_asset_postgres", container="/var/lib/postgresql"
                    )
                ],
"""
_POSTGRES_17_MOUNT = """\
                # Postgres 17 and older images keep data in
                # PGDATA=/var/lib/postgresql/data and declare it as a VOLUME, so
                # the volume is mounted there (a parent mount would leave the
                # data in an anonymous volume).
                volumes=[
                    VolumeMount(
                        host="fin_asset_postgres",
                        container="/var/lib/postgresql/data",
                    )
                ],
"""


def _major(version: str) -> int:
    return int(version.split(".", 1)[0])


@dataclass(frozen=True)
class MountFix:
    """Replace ``old`` with ``new`` in a plug's source when ``applies(version)``."""

    applies: Callable[[str], bool]
    old: str
    new: str
    why: str


#: Source edits for lines whose image keeps its data somewhere else.
MOUNT_FIXES: dict[str, list[MountFix]] = {
    "postgres": [
        MountFix(
            applies=lambda v: _major(v) < 18,
            old=_POSTGRES_18_MOUNT,
            new=_POSTGRES_17_MOUNT,
            why="Postgres <= 17 keeps PGDATA in /var/lib/postgresql/data",
        )
    ],
}

#: Image-declared VOLUMEs a plug deliberately leaves unmounted, with the reason.
UNMOUNTED_OK: dict[str, dict[str, str]] = {
    "mongodb": {
        "/data/configdb": "config-server metadata; a standalone mongod keeps "
        "its data in /data/db",
    },
}

#: Environment variables an image uses to name its data directory.
DATA_DIR_ENV = ("PGDATA",)


@dataclass
class Backfill:
    plug: str
    image: str
    version: str
    source: str = ""
    fixes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- rendering


def base_source(plug: str) -> str:
    return subprocess.run(
        ["git", "show", f"{BASE_COMMIT}:plugs/{plug}.py"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _replace_once(source: str, old: str, new: str, what: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"expected exactly one {what}, found {count}")
    return source.replace(old, new)


def render(plug: str, image: str, source: str) -> Backfill:
    """The plug ``source`` re-pinned to ``image`` (version, image, mount fixes)."""
    version = plug_versions.image_version(image)
    if version is None:
        raise ValueError(f"{plug}: '{image}' is not an exact image pin")

    current_version = plug_versions.declared_version(source)
    images = re.findall(r'\bimage="([^"]+)"', source)
    if current_version is None or len(images) != 1:
        raise ValueError(f"{plug}: expected one version and one image in the source")

    out = _replace_once(
        source,
        f'version = "{current_version}"',
        f'version = "{version}"',
        "version attribute",
    )
    out = _replace_once(out, f'image="{images[0]}"', f'image="{image}"', "image")
    result = Backfill(plug, image, version)
    for fix in MOUNT_FIXES.get(plug, []):
        if fix.applies(version):
            out = _replace_once(out, fix.old, fix.new, f"mount block ({fix.why})")
            result.fixes.append(fix.why)
    result.source = out
    return result


def plan(names: list[str]) -> list[Backfill]:
    unknown = sorted(set(names) - set(BACKFILL))
    if unknown:
        raise SystemExit(f"error: nothing to backfill for: {', '.join(unknown)}")
    rendered = []
    for plug, images in BACKFILL.items():
        if names and plug not in names:
            continue
        source = base_source(plug)
        rendered += [render(plug, image, source) for image in images]
    return rendered


# ------------------------------------------------------------------ checking


@dataclass
class LoadedSpec:
    meta: dict
    image: str
    mounts: list[str]


def load_rendered(item: Backfill, directory: Path) -> LoadedSpec:
    """Load a rendered file through fincli's loader (as ``<plug>.py``)."""
    from fincli.core.env import ProjectEnv
    from fincli.plugs.loader import load_plug_file

    path = directory / f"{item.plug}.py"
    path.write_text(item.source, encoding="utf-8")
    lp = load_plug_file(path)
    if lp is None:
        raise ValueError("failed to load (see loader warning above)")
    specs = lp.instance.asset_specs(ProjectEnv(cwd=REPO_ROOT, values={}))
    if len(specs) != 1:
        raise ValueError(f"expected one container spec, found {len(specs)}")
    spec = specs[0]
    return LoadedSpec(
        meta=publish_plugs.plug_metadata(path),
        image=spec.image,
        mounts=[volume.container for volume in spec.volumes],
    )


def plug_problems(item: Backfill, loaded: LoadedSpec) -> list[str]:
    problems = []
    if loaded.meta["name"] != item.plug:
        problems.append(f"declares name {loaded.meta['name']!r}")
    if loaded.meta["version"] != item.version:
        problems.append(f"declares version {loaded.meta['version']!r}")
    if loaded.image != item.image:
        problems.append(f"uses image {loaded.image!r}")
    return problems


def _inside(path: str, mount: str) -> bool:
    return path == mount or path.startswith(mount.rstrip("/") + "/")


def mount_problems(
    mounts: list[str], config: dict, allowed: dict[str, str] | None = None
) -> list[str]:
    """Problems with a plug's container mounts against its image ``config``.

    ``config`` is the OCI image config's ``config`` object (Volumes, Env).
    """
    allowed = allowed or {}
    problems = []
    for volume in sorted(config.get("Volumes") or {}):
        if volume in mounts or volume in allowed:
            continue
        hint = ""
        parents = [m for m in mounts if _inside(volume, m)]
        if parents:
            hint = f" (mounted at its parent {parents[0]}, which still leaves it anonymous)"
        problems.append(
            f"the image declares VOLUME {volume} but the plug does not mount it{hint}"
        )
    env = dict(entry.split("=", 1) for entry in config.get("Env") or [] if "=" in entry)
    for key in DATA_DIR_ENV:
        data_dir = env.get(key)
        if data_dir and not any(_inside(data_dir, m) for m in mounts):
            problems.append(f"{key}={data_dir} is outside every mount {mounts}")
    return problems


_MANIFEST_TYPES = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)


def _get_json(url: str, headers: dict[str, str]) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": "fin-plugs-backfill", **headers}
    )
    with urllib.request.urlopen(request, timeout=publish_plugs.TIMEOUT) as response:
        return json.loads(response.read())


#: Google's pull-through mirror of Docker Hub: same content-addressed images,
#: without Docker Hub's anonymous limit of 100 manifest reads an hour.
DOCKER_HUB_MIRROR = "https://mirror.gcr.io"


def image_config(image: str) -> dict:
    """The linux/amd64 image config (``Volumes``, ``Env``, …) from its registry.

    Docker Hub images are read from ``DOCKER_HUB_MIRROR`` first, then from
    Docker Hub itself.
    """
    reference, tag = image.rsplit(":", 1)
    if reference.startswith("mcr.microsoft.com/"):
        repo = reference.removeprefix("mcr.microsoft.com/")
        return _registry_config("https://mcr.microsoft.com", repo, tag, {})
    repo = reference.removeprefix("docker.io/")
    if "/" not in repo:
        repo = f"library/{repo}"
    try:
        return _registry_config(DOCKER_HUB_MIRROR, repo, tag, {})
    except (urllib.error.URLError, StopIteration, KeyError):
        pass
    token = _get_json(
        "https://auth.docker.io/token?service=registry.docker.io"
        f"&scope=repository:{repo}:pull",
        {},
    )["token"]
    return _registry_config(
        "https://registry-1.docker.io",
        repo,
        tag,
        {"Authorization": f"Bearer {token}"},
    )


def _registry_config(base: str, repo: str, tag: str, auth: dict[str, str]) -> dict:
    accept = {**auth, "Accept": _MANIFEST_TYPES}
    manifest = _get_json(f"{base}/v2/{repo}/manifests/{tag}", accept)
    if "manifests" in manifest:
        digest = next(
            m["digest"]
            for m in manifest["manifests"]
            if m.get("platform", {}).get("os") == "linux"
            and m["platform"].get("architecture") == "amd64"
        )
        manifest = _get_json(f"{base}/v2/{repo}/manifests/{digest}", accept)
    blob = _get_json(f"{base}/v2/{repo}/blobs/{manifest['config']['digest']}", auth)
    return blob.get("config") or {}


def check(items: list[Backfill], fetch_config=image_config) -> list[str]:
    """Load and mount-check every rendered file; print a report; return problems."""
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, item in enumerate(items):
            label = f"{item.plug} {item.version}"
            # A directory per version: reusing one path can load the previous
            # version's cached bytecode (same size, same mtime second).
            directory = Path(tmp) / str(index)
            directory.mkdir()
            try:
                loaded = load_rendered(item, directory)
                found = plug_problems(item, loaded)
                config = fetch_config(item.image)
                found += mount_problems(
                    loaded.mounts, config, UNMOUNTED_OK.get(item.plug)
                )
            except Exception as exc:  # report every version, not just the first
                found = [f"{type(exc).__name__}: {exc}"]
                loaded, config = None, {}
            volumes = ", ".join(sorted(config.get("Volumes") or {})) or "-"
            mounts = ", ".join(loaded.mounts) if loaded else "?"
            status = "ok" if not found else "FAIL"
            print(
                f"{status:4}  {label:24} {item.image:58} mounts={mounts}  "
                f"image volumes={volumes}"
                + (f"  [{'; '.join(item.fixes)}]" if item.fixes else "")
            )
            problems += [f"{label}: {p}" for p in found]
    return problems


# ---------------------------------------------------------------- publishing


def publish(items: list[Backfill], env: dict[str, str]) -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for index, item in enumerate(items):
            path = Path(tmp) / str(index) / f"{item.plug}.py"
            path.parent.mkdir()
            path.write_text(item.source, encoding="utf-8")
            meta = publish_plugs.plug_metadata(path)
            status, body = publish_plugs.publish(
                publish_plugs.build_request(
                    env["FIN_REGISTRY_URL"],
                    env["FIN_REGISTRY_CLIENT_ID"],
                    env["FIN_REGISTRY_CLIENT_SECRET"],
                    path,
                    meta,
                    backfill=True,
                )
            )
            if not publish_plugs.report(f"{item.plug} {item.version}", status, body):
                failures += 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("list", "check", "publish"):
        sub.add_parser(name).add_argument("names", nargs="*")
    render_cmd = sub.add_parser("render")
    render_cmd.add_argument("directory", type=Path)
    render_cmd.add_argument("names", nargs="*")
    args = parser.parse_args(argv)

    items = plan(args.names)

    if args.command == "list":
        for item in items:
            fixes = f"  [{'; '.join(item.fixes)}]" if item.fixes else ""
            print(f"{item.plug:12} {item.version:12} {item.image}{fixes}")
        print(f"{len(items)} version(s)")
        return 0

    if args.command == "render":
        for item in items:
            out = args.directory / item.plug / item.version / f"{item.plug}.py"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(item.source, encoding="utf-8")
        print(f"wrote {len(items)} file(s) under {args.directory}")
        return 0

    env = {}
    if args.command == "publish":
        env = publish_plugs.registry_env()
        if env is None:
            return 1

    problems = check(items)
    if problems:
        print(f"\n{len(problems)} problem(s):", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        if args.command == "publish":
            print("nothing published", file=sys.stderr)
        return 1
    print(f"\nall {len(items)} version(s) pass")
    if args.command == "check":
        return 0
    print()
    return publish(items, env)


if __name__ == "__main__":
    raise SystemExit(main())
