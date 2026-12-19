"""Verify startup ordering, --no-browser, and shutdown without touching the desktop."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import uvicorn

from src.common.server import DemoServer


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_once_after_bind(self):
        url = "http://127.0.0.1:8001"
        for ready, requested in [(True, url), (True, None), (False, url)]:
            with self.subTest(ready=ready, requested=requested), tempfile.TemporaryDirectory() as d:
                server = DemoServer(uvicorn.Config("unused", port=8001), requested)
                events = []

                async def bind(sockets):
                    server.started = ready
                    events.append("bind")

                with (patch.object(uvicorn.Server, "startup", side_effect=bind),
                      patch("src.common.server.get_storage_dir", return_value=Path(d)),
                      patch("src.common.server.asyncio.get_running_loop") as loop):
                    loop.return_value.run_in_executor.side_effect = lambda _, fn, link: events.append(link)
                    await server.startup()
                    if ready:
                        server.stop_file.touch()
                        self.assertTrue(await server.on_tick(5))
                    self.assertEqual(events, ["bind", url] if ready and requested else ["bind"])
