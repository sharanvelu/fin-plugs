---
title: Django
summary: Django application runtime (python + runserver, live autoreload).
---

## Overview

Runs your Django project on the official `python:<FIN_PYTHON_VERSION>-slim`
image (there is no maintained official Django image) with the built-in
development server. The project directory is bind-mounted at `/app`, so
runserver's polling autoreloader picks up source edits and restarts on save,
reliably across Docker bind mounts including macOS.

On container start the plug optionally apt-installs `FIN_APT_PACKAGES` (for
native dependencies that compile from source), pip-installs your
`FIN_REQUIREMENTS` file preferring binary wheels, then runs
`manage.py runserver 0.0.0.0:<FIN_DJANGO_PORT>`. A shared `fin_pip_cache`
volume keeps pip's cache warm, so reinstalls after `fin down` are fast.

Your project's `.env` is forwarded into the container's environment (Django
reads configuration from `os.environ`). Fin's own `FIN_*` control variables
are stripped so they don't leak into the app. `PYTHONUNBUFFERED` streams
runserver output to `fin logs`, and `PYTHONDONTWRITEBYTECODE` keeps `.pyc`
files out of the mounted project.

## Usage

Set `FIN_APP=django` in the project's `.env` and run `fin up`:

```dotenv filename=.env
FIN_APP=django
FIN_SITE=myapp.localhost
FIN_PYTHON_VERSION=3.12
FIN_PLUGS=postgres,redis

# Native build deps for e.g. psycopg2 / mysqlclient / lxml:
# FIN_APT_PACKAGES=build-essential libpq-dev
```

Pick a `FIN_PYTHON_VERSION` your pinned packages support; Django 4.1, for
example, supports Python 3.11 at most.

> [!WARNING] Native dependencies need build tooling
> The slim image has no compilers. If your project builds psycopg2, Pillow,
> mysqlclient or lxml from source, set `FIN_APT_PACKAGES` (for example
> `build-essential libpq-dev`) so they are installed before pip runs.
