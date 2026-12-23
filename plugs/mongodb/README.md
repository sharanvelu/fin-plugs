---
title: MongoDB
summary: Shared MongoDB database container.
---

## Overview

One MongoDB container shared across every Fin project (fixed name
`fin_mongodb`). Data persists in the `fin_asset_mongodb` volume across
restarts and `fin down asset`.

The plug's version is the `mongo` image it pins. The root user is created
from Fin's shared asset credentials on first start.

## Usage

List `mongodb` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=mongodb

MONGODB_URI=mongodb://fin:password@fin_mongodb:27017/fin?authSource=admin
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_mongodb:27017` |
| Host (from your machine) | `127.0.0.1:27017` |
| Username | `fin` (root, authenticates against `admin`) |
| Password | `password` |
| Default database | `fin` |
