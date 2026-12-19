"""Serve one local console and respond to this installation's stop script."""
import asyncio

import uvicorn

from .config import get_storage_dir
from .net_utils import open_dashboard


class DemoServer(uvicorn.Server):
    def __init__(self, config, open_url=None):
        super().__init__(config)
        self.open_url = open_url

    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            storage = get_storage_dir()
            storage.mkdir(parents=True, exist_ok=True)
            self.stop_file = storage / f"stop-{self.config.port}"
            self.stop_file.unlink(missing_ok=True)
            if self.open_url:
                # Uvicorn has finished lifespan startup and bound the listening socket.
                asyncio.get_running_loop().run_in_executor(None, open_dashboard, self.open_url)

    async def on_tick(self, counter):
        if counter % 5 == 0 and self.stop_file.exists():
            self.stop_file.unlink(missing_ok=True)
            return True
        return await super().on_tick(counter)


def serve(app, host, port, open_url=None):
    config = uvicorn.Config(app, host=host, port=port, log_level="warning", proxy_headers=False)
    DemoServer(config, open_url).run()
