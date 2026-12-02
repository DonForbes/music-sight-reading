"""Composer settings, read from the environment.

Locally they come from .env through compose.yaml (see .env.example); on Kubernetes from the
composer-config ConfigMap and the composer-llm Secret (see k8s/).

The model provider reads its own API key: ANTHROPIC_API_KEY for anthropic:* models,
OPENAI_API_KEY for openai:* models. Keys never go in a committed file.
"""

import os

# Pydantic AI model id, "<provider>:<model>", e.g. anthropic:claude-opus-5-5 or openai:<model>.
DEFAULT_MODEL = "anthropic:claude-opus-5-5"
# Separate from the backend's TASK_QUEUE, which shares a ConfigMap with this worker on Kubernetes.
DEFAULT_TASK_QUEUE = "music-composer"


def model_name() -> str:
    return os.environ.get("COMPOSER_MODEL", "").strip() or DEFAULT_MODEL


def task_queue() -> str:
    return os.environ.get("COMPOSER_TASK_QUEUE", "").strip() or DEFAULT_TASK_QUEUE
