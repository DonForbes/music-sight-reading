"""Temporal client/worker wiring shared by the API process and tests."""

import asyncio
import logging
import os

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.envconfig import ClientConfig
from temporalio.worker import Worker

from .workflows import UserWorkflow

TASK_QUEUE = os.environ.get("TASK_QUEUE", "sight-reading")
WORKFLOW_ID_PREFIX = "sight-reading-"

log = logging.getLogger(__name__)


def workflow_id_for(user_name: str) -> str:
    """Usernames are matched case-insensitively and with whitespace collapsed."""
    return WORKFLOW_ID_PREFIX + "-".join(user_name.split()).casefold()


def google_workflow_id_for(email: str) -> str:
    """Google accounts are keyed by email. Usernames cannot contain "@", so these never collide."""
    return WORKFLOW_ID_PREFIX + "google-" + email.casefold()


async def connect(attempts: int = 30, delay_seconds: float = 2.0) -> Client:
    """Connect using the SDK's environment configuration.

    Reads the TEMPORAL_PROFILE profile from the temporal.toml named by TEMPORAL_CONFIG_FILE
    (address, namespace, API key, TLS); TEMPORAL_* variables override the file.
    """
    config = ClientConfig.load_client_connect_config()
    config.setdefault("target_host", "localhost:7233")
    for attempt in range(1, attempts + 1):
        try:
            return await Client.connect(**config, data_converter=pydantic_data_converter)
        except RuntimeError as err:
            if attempt == attempts:
                raise
            log.warning("Temporal not reachable (%s), retrying in %ss", err, delay_seconds)
            await asyncio.sleep(delay_seconds)
    raise AssertionError("unreachable")


def create_worker(client: Client, task_queue: str = TASK_QUEUE) -> Worker:
    return Worker(client, task_queue=task_queue, workflows=[UserWorkflow])
