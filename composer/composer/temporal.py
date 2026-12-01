"""Temporal client and worker wiring shared by the worker, the CLI and the tests."""

from pydantic_ai.durable_exec.temporal import PydanticAIPlugin
from temporalio.client import Client
from temporalio.envconfig import ClientConfig
from temporalio.worker import Worker

from .workflows import PieceWorkflow


async def connect() -> Client:
    """Connect using the SDK's environment configuration, as the backend does.

    Reads the TEMPORAL_PROFILE profile from the temporal.toml named by TEMPORAL_CONFIG_FILE
    (address, namespace, API key, TLS); TEMPORAL_* variables override the file.

    PydanticAIPlugin supplies the payload converter (so no pydantic_data_converter here) and the
    workflow sandbox settings. Workers built from this client inherit it, and it registers the
    activities of every agent listed in a workflow's __pydantic_ai_agents__.
    """
    config = ClientConfig.load_client_connect_config()
    config.setdefault("target_host", "localhost:7233")
    return await Client.connect(**config, plugins=[PydanticAIPlugin()])


def create_worker(client: Client, task_queue: str, workflow: type = PieceWorkflow) -> Worker:
    return Worker(client, task_queue=task_queue, workflows=[workflow])
