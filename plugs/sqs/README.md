---
title: SQS (ElasticMQ)
summary: Shared SQS-compatible queue container (ElasticMQ).
---

## Overview

One ElasticMQ container shared across every Fin project (fixed name
`fin_sqs`). ElasticMQ is a lightweight in-memory server that implements the
Amazon SQS API, far cheaper to run locally than LocalStack for projects that
only need queues.

Queues and messages live in memory and are gone when the container restarts.
No real credentials are needed: any AWS access key and secret pair is
accepted. The bundled web UI shows queues and message counts.

The plug's version is the ElasticMQ image it pins.

## Usage

List `sqs` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=sqs

QUEUE_CONNECTION=sqs
SQS_PREFIX=http://fin_sqs:9324/000000000000
AWS_DEFAULT_REGION=us-east-1
AWS_ACCESS_KEY_ID=fin
AWS_SECRET_ACCESS_KEY=password
```

## Connecting

| Property | Value |
| --- | --- |
| SQS endpoint (from containers) | `http://fin_sqs:9324` |
| SQS endpoint (from your machine) | `http://127.0.0.1:9324` |
| Web UI | `http://sqs.localhost` or `http://127.0.0.1:9325` |
| Credentials | any (not checked) |
