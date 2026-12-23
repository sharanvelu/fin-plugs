---
title: SQL Server
summary: Shared Microsoft SQL Server container.
---

## Overview

One Microsoft SQL Server container shared across every Fin project (fixed
name `fin_mssql`). Data persists in the `fin_asset_mssql` volume across
restarts and `fin down asset`. The EULA is accepted for you
(`ACCEPT_EULA=Y`).

The plug's version maps the image tag to numbers: `2025-CU11-GDR1` becomes
`2025.11.1` (year, cumulative update, GDR).

SQL Server refuses to start with a weak SA password (it needs 8 or more
characters from at least three of: uppercase, lowercase, digits, symbols).
Fin's shared asset password is lowercase only, so the SA password is that
password with `A1!` appended.

## Usage

List `mssql` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=mssql

DB_CONNECTION=sqlsrv
DB_HOST=fin_mssql
DB_PORT=1433
DB_USERNAME=sa
DB_PASSWORD=passwordA1!
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_mssql,1433` |
| Host (from your machine) | `127.0.0.1,1433` |
| Username | `sa` |
| Password | `passwordA1!` |

> [!TIP] Trust the server certificate
> The server uses a self-signed certificate. Clients that verify TLS need
> `TrustServerCertificate=yes` (for example `Encrypt=yes;TrustServerCertificate=yes`).
