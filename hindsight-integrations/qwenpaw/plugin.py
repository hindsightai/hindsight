# -*- coding: utf-8 -*-
"""Hindsight memory plugin entry point."""

from qwenpaw.plugins.api import PluginApi

from .backend import TOOL_POLICY_NAME, HindsightMemoryConfig, HindsightMemoryManager


class HindsightMemoryPlugin:
    """Register the Hindsight backend and how its search tool is governed."""

    def register(self, api: PluginApi) -> None:
        api.register_memory_backend(
            backend_id="hindsight",
            factory=HindsightMemoryManager,
            label="Hindsight",
            config_schema=HindsightMemoryConfig,
            metadata={
                "description": "Hindsight long-term memory (Cloud or self-hosted)",
                "network_access": True,
                "secret_fields": ["api_key"],
                "tools": {
                    "memory_search": {
                        "policy_name": TOOL_POLICY_NAME,
                        "tool_type": "network",
                        "target_param": "query",
                    },
                },
            },
        )


plugin = HindsightMemoryPlugin()
