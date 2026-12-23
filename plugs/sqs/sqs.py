"""Shared SQS-compatible queue asset plug (fixed name ``fin_sqs``).

Backed by ElasticMQ, a lightweight in-memory server implementing the SQS
API — far cheaper to run locally than LocalStack for projects that only need
queues. No credentials: any AWS access key/secret pair is accepted by
clients pointed at its endpoint (``http://localhost:9324``). The bundled web
UI listens on 9325.
"""

from __future__ import annotations

from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping


class SQSPlug(FinPlug):
    name = "sqs"
    version = "1.7.1-1"
    plug_type = PlugType.ASSET
    description = "Shared SQS-compatible queue container (ElasticMQ)."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="sqs",
                image="softwaremill/elasticmq-native:1.7.1",
                container_name="fin_sqs",
                ports=[
                    # SQS API.
                    PortMapping(container=9324, host=9324),
                    # Web UI.
                    PortMapping(container=9325, host=9325),
                ],
                web_exposed=True,
                web_port=9325,
            )
        ]
