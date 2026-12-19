# -*- coding: utf-8 -*-
"""A stand-in Hindsight server, so tests run the real client over real HTTP."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestServer
from agentscope.message import Msg, TextBlock

from backend import HindsightMemoryManager
from qwenpaw.memory import MemoryBackendContext


@dataclass
class Request:
    method: str
    path: str
    headers: dict
    body: dict


@dataclass
class Failure:
    status: int
    detail: str = "failed"
    headers: dict = field(default_factory=dict)


@dataclass
class FakeHindsight:
    url: str = ""
    version: str = "0.10.0"
    # Path -> status to answer it with instead of the version.
    version_errors: dict = field(default_factory=dict)
    memories: list = field(default_factory=list)
    requests: list = field(default_factory=list)
    # Consumed one per request, before the normal answer.
    retain_failures: list = field(default_factory=list)
    recall_failures: list = field(default_factory=list)

    def sent(self, suffix: str) -> list:
        return [r for r in self.requests if r.path.endswith(suffix)]

    @property
    def retains(self) -> list:
        """Every retain request, including ones that were answered with a failure."""
        return [r for r in self.requests if r.method == "POST" and r.path.endswith("/memories")]

    async def record(self, request: web.Request) -> Request:
        body = await request.json() if request.can_read_body else {}
        seen = Request(request.method, request.path, dict(request.headers), body)
        self.requests.append(seen)
        return seen


def _failed(failure: Failure) -> web.Response:
    return web.json_response({"detail": failure.detail}, status=failure.status, headers=failure.headers)


@pytest_asyncio.fixture
async def server():
    fake = FakeHindsight()

    async def version(request):
        await fake.record(request)
        if request.path in fake.version_errors:
            return _failed(Failure(fake.version_errors[request.path]))
        return web.json_response({"api_version": fake.version})

    async def retain(request):
        seen = await fake.record(request)
        if fake.retain_failures:
            return _failed(fake.retain_failures.pop(0))
        return web.json_response(
            {
                "success": True,
                "bank_id": request.match_info["bank"],
                "items_count": len(seen.body["items"]),
                "async": True,
                "operation_id": seen.body.get("operation_id"),
            },
        )

    async def recall(request):
        await fake.record(request)
        if fake.recall_failures:
            return _failed(fake.recall_failures.pop(0))
        return web.json_response(
            {"results": [{"id": str(i), **m} for i, m in enumerate(fake.memories)]},
        )

    app = web.Application()
    app.router.add_get("/version", version)
    app.router.add_get("/v1/version", version)
    app.router.add_post("/v1/default/banks/{bank}/memories", retain)
    app.router.add_post("/v1/default/banks/{bank}/memories/recall", recall)
    test_server = TestServer(app)
    await test_server.start_server()
    fake.url = str(test_server.make_url("")).rstrip("/")
    try:
        yield fake
    finally:
        await test_server.close()


@pytest_asyncio.fixture
async def start_manager(server, tmp_path):
    """Start managers against the stand-in server and close them afterwards."""
    managers = []

    async def start(agent_id: str = "agent-1", language: str = "en", **config):
        manager = HindsightMemoryManager(
            MemoryBackendContext(
                agent_id=agent_id,
                working_dir=tmp_path / "workspace",
                host_working_dir=tmp_path / "host",
                backend_config={"base_url": server.url, "api_key": "secret-key", **config},
                language=language,
            ),
        )
        managers.append(manager)
        await manager.start()
        return manager

    try:
        yield start
    finally:
        for manager in managers:
            assert await manager.close()


def _message(role: str, text: str) -> Msg:
    return Msg(name=role, role=role, content=[TextBlock(type="text", text=text)])


@pytest.fixture
def user():
    return lambda text: _message("user", text)


@pytest.fixture
def assistant():
    return lambda text: _message("assistant", text)


@pytest.fixture(autouse=True)
def capture_qwenpaw_logs(monkeypatch):
    monkeypatch.setattr(logging.getLogger("qwenpaw"), "propagate", True)
