---
title: MySQL
summary: Shared MySQL database container.
---

## Overview

One MySQL container shared across every Fin project (fixed name
`fin_mysql`), so all your projects reuse the same database server. Data
persists in the `fin_asset_mysql` volume across restarts and
`fin down asset`.

The plug's version is the MySQL image it pins. The 8.4 LTS line is published
too: `fin plugs install mysql --version=8.4.13` (or
`fin plugs update mysql --version=8.4.13`). MySQL cannot start an existing
data directory on an older version, so dump and restore before moving down.

`fin up` creates the project's `DB_DATABASE` in the shared server. It waits
until the server accepts connections first, so it never races a server that
is still booting.

## Usage

List `mysql` in `FIN_PLUGS` (or enable it everywhere with
`fin config enable mysql`) and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=mysql

DB_CONNECTION=mysql
DB_HOST=fin_mysql
DB_PORT=3306
DB_DATABASE=myapp
DB_USERNAME=fin
DB_PASSWORD=password
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_mysql` |
| Host (from your machine) | `127.0.0.1:3306` |
| Username | `fin` |
| Password | `password` (also the root password) |
| Default database | `fin` |

> [!NOTE] Local-development credentials
> Credentials are fixed and shared across every project on the machine. This
> is a local-development convenience, not a production setup.
