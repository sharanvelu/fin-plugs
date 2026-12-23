---
title: MariaDB
summary: Shared MariaDB database container.
---

## Overview

One MariaDB container shared across every Fin project (fixed name
`fin_mariadb`). Data persists in the `fin_asset_mariadb` volume across
restarts and `fin down asset`. `MARIADB_AUTO_UPGRADE` is on, so moving the
plug to a newer MariaDB version upgrades the data directory on first start.

The plug's version is the MariaDB image it pins.

> [!WARNING] MariaDB and MySQL share port 3306
> Both publish host port 3306, so enable only one of `mariadb` and `mysql`.
> `fin up` creates `DB_DATABASE` automatically only in the `mysql` asset;
> with MariaDB, create the project database yourself.

## Usage

List `mariadb` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=mariadb

DB_CONNECTION=mariadb
DB_HOST=fin_mariadb
DB_PORT=3306
DB_DATABASE=fin
DB_USERNAME=fin
DB_PASSWORD=password
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_mariadb` |
| Host (from your machine) | `127.0.0.1:3306` |
| Username | `fin` |
| Password | `password` (also the root password) |
| Default database | `fin` |
