"""Temporal client and worker wiring shared by the worker, the CLI and the tests."""

import os

from pydantic_ai.durable_exec.temporal import PydanticAIPlugin
from temporalio.client import Client
from temporalio.envconfig import ClientConfig
from temporalio.worker import Worker

from .nexus_handler import ComposerServiceHandler
from .workflows import PieceWorkflow

# The composer lives in its own namespace (music-composer), so where its settings sit next to the
# backend's (Docker Compose's .env), these override the shared TEMPORAL_* values for it alone.
COMPOSER_OVERRIDES = {
    "COMPOSER_TEMPORAL_ADDRESS": "target_host",
    "COMPOSER_TEMPORAL_NAMESPACE": "namespace",
    "COMPOSER_TEMPORAL_API_KEY": "api_key",
}


async def connect() -> Client:
    """Connect using the SDK's environment configuration, as the backend does.

    Reads the TEMPORAL_PROFILE profile from the temporal.toml named by TEMPORAL_CONFIG_FILE
    (address, namespace, API key, TLS); TEMPORAL_* variables override the file, and
    COMPOSER_TEMPORAL_* variables override both.

    PydanticAIPlugin supplies the payload converter (so no pydantic_data_converter here) and the
    workflow sandbox settings. Workers built from this client inherit it, and it registers the
    activities of every agent listed in a workflow's __pydantic_ai_agents__.
    """
    config = ClientConfig.load_client_connect_config()
    config.setdefault("target_host", "localhost:7233")
    for variable, key in COMPOSER_OVERRIDES.items():
        if value := os.environ.get(variable, "").strip():
            config[key] = value  # type: ignore[literal-required]
    if config.get("api_key") and not config.get("tls"):
        config["tls"] = True  # As the SDK does for TEMPORAL_API_KEY.
    return await Client.connect(**config, plugins=[PydanticAIPlugin()])


def create_worker(client: Client, task_queue: str, workflow: type = PieceWorkflow) -> Worker:
    """Runs the piece workflows and serves the composer's Nexus operations, on the same task queue
    as the Nexus endpoint targets."""
    return Worker(client, task_queue=task_queue, workflows=[workflow], nexus_service_handlers=[ComposerServiceHandler()])
