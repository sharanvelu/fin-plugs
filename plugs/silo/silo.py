"""Shared Silo asset plug (fixed name ``fin_silo``).

Silo (https://silo.pgsty.com) is the Pigsty community's fork of MinIO: an
S3-compatible object store that keeps MinIO's API, configuration (``MINIO_*``
env vars) and on-disk format. One container is shared across every Fin
project. Credentials come from Fin's system config (``Config.ASSET_*``).

Host ports are 9000 (S3 API) and 9001 (web console), the same as the ``minio``
plug, so the two cannot run at the same time.
"""

from __future__ import annotations

from pathlib import Path

from fincli.config import Config
from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class SiloPlug(FinPlug):
    name = "silo"
    version = "2026.12.7-1"
    plug_type = PlugType.ASSET
    description = "Shared Silo (MinIO fork) S3-compatible Object Storage Container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="silo",
                image="docker.io/pgsty/silo:RELEASE.2026-12-07T07-00-00Z",
                container_name="fin_silo",
                environment={
                    "MINIO_UPDATE": "off",
                    "MINIO_ROOT_USER": Config.ASSET_USERNAME,
                    "MINIO_ROOT_PASSWORD": Config.ASSET_PASSWORD,
                },
                command=["server", "/data", "--console-address", ":9001"],
                ports=[
                    # S3 API.
                    PortMapping(container=9000, host=9000),
                    # Web console.
                    PortMapping(container=9001, host=9001),
                ],
                volumes=[
                    VolumeMount(
                        host=f"{Path.home()}/Documents/silo/data", container="/data"
                    )
                ],
                web_exposed=True,
                web_port=9001,
            )
        ]
