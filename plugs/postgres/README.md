---
title: PostgreSQL
summary: Shared PostgreSQL database container.
---

## Overview

One PostgreSQL (alpine) container shared across every Fin project (fixed
name `fin_postgres`). Data persists in the `fin_asset_postgres` volume across
restarts and `fin down asset`.

The plug's version is the Postgres image it pins. Older major lines are
published too (18.7, 17.12 and 16.16), so
`fin plugs install postgres --version=17.12` picks the server your project
needs. Postgres 18 and newer keep their data in a major-versioned
subdirectory, so those versions mount the volume at `/var/lib/postgresql`;
17 and older mount `/var/lib/postgresql/data`. A data directory from one
major won't start on another, so dump and restore when switching majors.

`fin up` creates the project's `DB_DATABASE` in the shared server, after
waiting until the server accepts connections.

## Usage

List `postgres` in `FIN_PLUGS` (or enable it everywhere with
`fin config enable postgres`) and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=postgres

DB_CONNECTION=pgsql
DB_HOST=fin_postgres
DB_PORT=5432
DB_DATABASE=myapp
DB_USERNAME=fin
DB_PASSWORD=password
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_postgres` |
| Host (from your machine) | `127.0.0.1:5432` |
| Username | `fin` |
| Password | `password` |
| Default database | `fin` |

> [!NOTE] Local-development credentials
> Credentials are fixed and shared across every project on the machine. This
> is a local-development convenience, not a production setup.
