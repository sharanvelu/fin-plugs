---
title: Laravel
summary: Laravel / PHP application runtime (nginx + php-fpm + supervisord).
---

## Overview

Runs your Laravel project in a single container that bundles nginx, php-fpm
and supervisord (the `sharanvelu/laravel-php` image, tagged by
`FIN_PHP_VERSION` and overridable with `FIN_DOCKER_IMAGE`). The project
directory is bind-mounted at `/var/www/html`, and the container serves on
port 80 behind the Traefik proxy at your `FIN_SITE` hostname.

The host's `~/.composer` directory is shared into the container, so the
composer cache and configuration stay warm across projects and container
rebuilds. The plug also opts into CA-certificate installation: any `.pem` or
`.crt` in `~/.fin/certs` is installed into the container's trust store on
every `fin up`.

Commands that wrap artisan and composer run interactively, so prompts
(`vendor:publish`, `make:model`, migrate's production guard, composer's
questions) work as they would locally. When fin isn't attached to a TTY
(piped or CI), execution falls back to streaming.

## Usage

Set `FIN_APP=laravel` in the project's `.env` and run `fin up`:

```dotenv filename=.env
FIN_APP=laravel
FIN_SITE=myapp.localhost
FIN_PHP_VERSION=8.3
FIN_COMPOSER_VERSION=2
FIN_PLUGS=mysql,redis
```

Then use the commands below, for example `fin artisan migrate` or
`fin composer require laravel/sanctum`.

> [!TIP] CA certificates
> The image is Debian-based, so the certificate defaults apply: certs from
> `~/.fin/certs` land in `/usr/local/share/ca-certificates` and
> `update-ca-certificates` runs on every `fin up`.
