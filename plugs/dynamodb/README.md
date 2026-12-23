---
title: DynamoDB Local
summary: Shared DynamoDB Local container.
---

## Overview

One DynamoDB Local container (Amazon's official emulator) shared across
every Fin project (fixed name `fin_dynamodb`). It runs with `-sharedDb`, so
every client sees the same tables regardless of the credentials or region it
uses. Tables persist in the `fin_asset_dynamodb` volume.

DynamoDB Local needs no real credentials: any AWS access key and secret pair
is accepted. The plug's version is the emulator image it pins.

## Usage

List `dynamodb` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=dynamodb

DYNAMODB_ENDPOINT=http://fin_dynamodb:8000
AWS_DEFAULT_REGION=us-east-1
AWS_ACCESS_KEY_ID=fin
AWS_SECRET_ACCESS_KEY=password
```

## Connecting

| Property | Value |
| --- | --- |
| Endpoint (from containers) | `http://fin_dynamodb:8000` |
| Endpoint (from your machine) | `http://127.0.0.1:8000` |
| Credentials | any (not checked) |

> [!TIP] Port 8000 is also Django's default
> The emulator publishes host port 8000. Django's runserver binds port 8000
> inside its own container only, so the two do not clash.
