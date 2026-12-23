#!/usr/bin/env python3
"""Generate a plug's manifest.json — the facts its docs page renders.

The docs site (fin-site) shows each plug version's env vars, commands and
containers from this manifest, and the prose from the plug's ``README.md``.
Both are published to the plug registry with the version
(``publish_plugs.py``) and are immutable there, so nothing is written twice and
the tables always match the code they describe.

The manifest is **generated**, never hand-written: the plug is loaded through
the real fincli loader and its ``env_spec()``, ``commands()`` and container
specs are serialized (schema 1)::

    {"schema": 1, "name", "version", "type", "description",
     "env":        [{"name", "required", "default", "choices", "type", "description"}],
     "commands":   [{"name", "help", "aliases"}],
     "containers": [{"service", "container_name", "image", "ports", "volumes",
                     "web_port", "workdir_mount"}]}

ASSET containers come from ``asset_specs()`` with an empty project env (asset
specs ignore project values). An APP's primary container is rendered with an
example env: each variable's default, else its first choice, else a
``<NAME>`` placeholder for required ones (optional variables without a default
stay unset). Paths are made machine-independent: the home directory becomes
``~`` and the project directory ``<project>``, so the output is identical on
every machine. Commands keep the plug's declared order. Output is
deterministic (sorted keys, 2-space indent, trailing newline).

Usage:
    python3 scripts/plug_manifest.py <name>     # print one plug's manifest

Standard library only (plus fincli for the loader).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plug_versions  # noqa: E402

REPO_ROOT = plug_versions.REPO_ROOT

#: The manifest schema the registry and docs site accept.
SCHEMA = 1

#: Stand-in project directory; rewritten to ``<project>`` in the output.
_PROJECT_DIR = Path("/__fin_project__")


def _portable(path: str) -> str:
    """``path`` with the home and project directories made machine-independent."""
    home = str(Path.home())
    project = str(_PROJECT_DIR)
    if path == project or path.startswith(project + "/"):
        return "<project>" + path[len(project) :]
    if path == home or path.startswith(home + "/"):
        return "~" + path[len(home) :]
    return path


def _env_var(var) -> dict:
    return {
        "name": var.name,
        "required": bool(var.required),
        "default": None if var.default is None else str(var.default),
        "choices": None if var.choices is None else [str(c) for c in var.choices],
        "type": getattr(var.value_type, "__name__", "str"),
        "description": var.description or "",
    }


def _example_env(spec) -> dict[str, str]:
    """Values an APP's primary spec is rendered with (see module docstring)."""
    values: dict[str, str] = {}
    for var in spec.variables:
        if var.default is not None:
            values[var.name] = str(var.default)
        elif var.choices:
            values[var.name] = str(var.choices[0])
        elif var.required:
            values[var.name] = f"<{var.name}>"
    return values


def _container(spec) -> dict:
    ports = []
    for port in spec.ports:
        target = f"{port.container}/{port.protocol}"
        ports.append(target if port.host is None else f"{port.host}:{target}")
    return {
        "service": spec.service,
        "container_name": spec.container_name or f"<project>-{spec.name_suffix}",
        "image": spec.image,
        "ports": ports,
        "volumes": [
            f"{_portable(v.host)}:{_portable(v.container)}:{v.mode}"
            for v in spec.volumes
        ],
        "web_port": spec.web_port,
        "workdir_mount": spec.workdir_mount,
    }


def build_manifest(path: Path) -> dict:
    """The manifest of the plug file at ``path`` (raises SystemExit if it won't load)."""
    from fincli.core.env import ProjectEnv
    from fincli.plugs.base import PlugType
    from fincli.plugs.loader import load_plug_file

    lp = load_plug_file(path)
    if lp is None:
        raise SystemExit(
            f"error: {path} failed to load — fix the plug (see loader warning above)"
        )
    plug = lp.instance
    env_spec = plug.env_spec()

    if plug.plug_type == PlugType.ASSET:
        specs = plug.asset_specs(ProjectEnv(cwd=_PROJECT_DIR, values={}))
    else:
        env = ProjectEnv(cwd=_PROJECT_DIR, values=_example_env(env_spec))
        try:
            primary = plug.primary_spec(env)
        except Exception:  # noqa: BLE001 - an example env may not satisfy every plug
            primary = None
        specs = [primary] if primary is not None else []
    return {
        "schema": SCHEMA,
        "name": plug.name,
        "version": str(plug.version),
        "type": plug.plug_type.value,
        "description": plug.description,
        "env": [_env_var(var) for var in env_spec.variables],
        "commands": [
            {"name": name, "help": cmd.help or "", "aliases": list(cmd.aliases)}
            for name, cmd in plug.commands().items()
        ],
        "containers": [_container(spec) for spec in specs],
    }


def manifest_bytes(path: Path) -> bytes:
    """The manifest serialized exactly as it is published."""
    text = json.dumps(
        build_manifest(path), indent=2, sort_keys=True, ensure_ascii=False
    )
    return (text + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("name", help="the plug to describe")
    args = parser.parse_args(argv)
    path = plug_versions.plug_file(args.name)
    if not path.is_file():
        print(f"error: no such plug: {args.name}", file=sys.stderr)
        return 1
    sys.stdout.write(manifest_bytes(path).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
