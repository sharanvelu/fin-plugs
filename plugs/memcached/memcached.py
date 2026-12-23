"""Shared Memcached asset plug (fixed name ``fin_memcached``).

Memcached is a pure in-memory cache with no persistence and no
authentication, so this plug has no credentials and no volume.
"""

from __future__ import annotations

from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping


class MemcachedPlug(FinPlug):
    name = "memcached"
    version = "1.6.47-1"
    plug_type = PlugType.ASSET
    description = "Shared Memcached container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="memcached",
                image="memcached:1.6.47-alpine",
                container_name="fin_memcached",
                ports=[PortMapping(container=11211, host=11211)],
            )
        ]
