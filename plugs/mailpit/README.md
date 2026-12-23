---
title: Mailpit
summary: Shared Mailpit SMTP catch-all with a web UI.
---

## Overview

One Mailpit container shared across every Fin project (fixed name
`fin_mailpit`). It accepts all outgoing mail from your projects on SMTP port
1025, with no authentication, and shows every message in a web UI. Nothing
is ever delivered to a real inbox.

Messages are kept in memory, so they are gone when the container restarts.
The plug's version is the Mailpit image it pins.

## Usage

List `mailpit` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=mailpit

MAIL_MAILER=smtp
MAIL_HOST=fin_mailpit
MAIL_PORT=1025
MAIL_USERNAME=null
MAIL_PASSWORD=null
MAIL_ENCRYPTION=null
```

## Connecting

| Property | Value |
| --- | --- |
| SMTP (from containers) | `fin_mailpit:1025` |
| SMTP (from your machine) | `127.0.0.1:1025` |
| Web UI | `http://mailpit.localhost` or `http://127.0.0.1:8025` |
| Authentication | none |
