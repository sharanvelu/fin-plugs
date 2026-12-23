"""Shared DynamoDB Local asset plug (fixed name ``fin_dynamodb``).

Amazon's DynamoDB Local emulator needs no credentials — any AWS access
key/secret pair is accepted by clients pointed at its endpoint
(``http://localhost:8000``).
"""

from __future__ import annotations

from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class DynamoDBPlug(FinPlug):
    name = "dynamodb"
    version = "3.3.2-1"
    plug_type = PlugType.ASSET
    description = "Shared DynamoDB Local container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="dynamodb",
                image="amazon/dynamodb-local:3.3.2",
                container_name="fin_dynamodb",
                command=["-jar", "DynamoDBLocal.jar", "-sharedDb", "-dbPath", "./data"],
                ports=[PortMapping(container=8000, host=8000)],
                volumes=[
                    VolumeMount(
                        host="fin_asset_dynamodb", container="/home/dynamodblocal/data"
                    )
                ],
            )
        ]
