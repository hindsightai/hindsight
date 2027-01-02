# -*- coding: utf-8 -*-
"""Install the plugin with QwenPaw's own loader and use it through the memory registry."""

import json
import shutil
from pathlib import Path

from qwenpaw.governance.tool_registry import DEFAULT_REGISTRY
from qwenpaw.memory import MemoryBackendContext, memory_registry
from qwenpaw.plugins.testing import PluginTestHost

ROOT = Path(__file__).resolve().parents[1]


def packaged_copy(target: Path) -> Path:
    """Lay the plugin out as build_package.sh does, with a placeholder UI bundle."""
    (target / "frontend" / "dist").mkdir(parents=True)
    (target / "frontend" / "dist" / "index.js").write_text("")
    for name in ("plugin.json", "plugin.py", "requirements.txt"):
        shutil.copy(ROOT / name, target / name)
    shutil.copytree(ROOT / "backend", target / "backend", ignore=shutil.ignore_patterns("__pycache__"))
    return target


async def test_install_register_and_use(server, tmp_path, user):
    server.memories = [{"text": "The user's dog is Biscuit."}]
    source = packaged_copy(tmp_path / "source")

    async with PluginTestHost(tmp_path / "host") as host:
        await host.install(source)
        registration = memory_registry.get_registration("hindsight")
        manager = memory_registry.create(
            "hindsight",
            MemoryBackendContext(
                agent_id="test",
                working_dir=tmp_path / "workspace",
                host_working_dir=tmp_path / "host",
                backend_config={"base_url": server.url, "api_key": "secret-key"},
                language="en",
            ),
        )
        await manager.start()
        saved = await manager.auto_memory([user("My dog is Biscuit.")], session_id="s")
        found = await manager.memory_search("dog name")
        governed = DEFAULT_REGISTRY.get_type("HindsightMemorySearch")
        await manager.close()

    assert registration.label == "Hindsight"
    assert registration.metadata["secret_fields"] == ["api_key"]
    assert governed == "network"
    assert "Saved 1 message" in saved
    assert "Biscuit" in found.content[0].text
    assert server.retains[0].path == "/v1/default/banks/qwenpaw-test/memories"


def test_versions_agree():
    manifest = json.loads((ROOT / "plugin.json").read_text())
    from backend.manager import PLUGIN_VERSION

    assert manifest["version"] == PLUGIN_VERSION
    assert f'version = "{PLUGIN_VERSION}"' in (ROOT / "pyproject.toml").read_text()
