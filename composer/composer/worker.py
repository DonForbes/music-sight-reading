"""Run the composer worker: python -m composer.worker"""

import asyncio
import logging

from . import config
from .temporal import connect, create_worker

log = logging.getLogger(__name__)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    client = await connect()
    task_queue = config.task_queue()
    log.info("Composer worker on task queue %s using model %s", task_queue, config.model_name())
    await create_worker(client, task_queue).run()


if __name__ == "__main__":
    asyncio.run(main())
