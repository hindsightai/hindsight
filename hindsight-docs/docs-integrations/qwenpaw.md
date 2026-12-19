---
sidebar_position: 43
title: "QwenPaw Persistent Memory with Hindsight | Integration"
description: "Give QwenPaw agents long-term memory with Hindsight. A memory backend plugin that recalls before each reply, saves conversations, and adds a memory_search tool."
---

# QwenPaw

Long-term memory for [QwenPaw](https://github.com/agentscope-ai/QwenPaw) Agents with [Hindsight](https://hindsight.ai), on Hindsight Cloud or your own server. The plugin adds Hindsight as a QwenPaw memory backend:

- **Automatic recall** before each reply, based on what the user just asked.
- **Saves conversations** after each turn, and when you run `/new` or `/compact`.
- **`memory_search` tool** the Agent can call when the recalled context is not enough.

## Requirements

- QwenPaw 2.3.0 or later.
- A Hindsight server: [Hindsight Cloud](https://ui.hindsight.ai) with an API key, or a [self-hosted server](/developer/installation). Version 0.9.1 or later is recommended (older servers work, but store each turn as a separate document).

## Installation

The plugin is not listed on the AgentScope marketplace yet, so install it from source.

Build the package from a checkout of the repository. This needs Node.js and `zip`:

```bash
git clone https://github.com/hindsightai/hindsight.git
cd hindsight/hindsight-integrations/qwenpaw
./build_package.sh
```

With QwenPaw running, install the zip:

```bash
qwenpaw plugin install dist/memory-hindsight-0.1.0.zip
```

With QwenPaw stopped, the CLI only accepts a folder, so unzip first:

```bash
unzip dist/memory-hindsight-0.1.0.zip -d dist/unpacked
qwenpaw plugin install dist/unpacked/memory-hindsight
```

QwenPaw installs the plugin's Python dependencies from its `requirements.txt`. It needs a recent pip to do so; if it reports `Unsafe pip`, upgrade pip in QwenPaw's Python environment.

To upgrade, stop QwenPaw and install the new folder with `--force`. QwenPaw will not replace a memory backend that an Agent is using.

## Configure

In the console, open the Agent's **Configuration**. Under **Workspace** → **Advanced runtime**, set **Long-term Memory Management Backend** to **Hindsight**, then fill in the settings on the **Memory** tab.

The same settings live in the Agent's `agent.json`:

```json
{
  "running": {
    "memory_manager_backend": "hindsight",
    "memory_backend_configs": {
      "hindsight": {
        "base_url": "https://api.hindsight.ai",
        "api_key": "<your API key>"
      }
    }
  }
}
```

| Setting             | Default                    | Meaning                                               |
| ------------------- | -------------------------- | ----------------------------------------------------- |
| `base_url`          | `https://api.hindsight.ai` | Hindsight Cloud, or your server's address             |
| `api_key`           | empty                      | Required for Cloud; optional for a self-hosted server |
| `bank_id`           | `qwenpaw-<agent id>`       | Memory bank to read and write                         |
| `auto_recall`       | `true`                     | Recall memories before each reply                     |
| `auto_retain`       | `true`                     | Save conversations                                    |
| `max_results`       | `10`                       | Most memories returned per search (1–50)              |
| `recall_budget`     | `mid`                      | `low`, `mid` or `high`: speed against thoroughness    |
| `recall_max_tokens` | `1024`                     | Token limit for recalled memories                     |
| `request_timeout`   | `15`                       | Seconds to wait for a request; caps a whole recall    |

The API key is masked in the console and in the running-config API, and the plugin never logs it. Like other QwenPaw settings, it is stored as plain text in `agent.json`.

## What is stored, and who can recall it

- **Saved:** the text of user and assistant messages, their timestamps, and the Agent id. Tool calls, tool results, attachments, reasoning and recalled memories are not sent. Neither are the loop prompts, system notices and skill instructions that QwenPaw adds.
- **Memory is per Agent**, not per chat or per person. Anyone who can talk to an Agent, through any channel, can be shown what it learned from someone else. Use separate Agents, or turn saving off, if that matters.
- **Documents:** each chat session becomes one Hindsight document that grows turn by turn. The document id holds a hash of the session id, so channel user ids are not sent. If the server is too old, or its version cannot be read, a batch is saved as a separate document instead.
- **Shared banks:** the default bank name depends only on the Agent id. Two QwenPaw installs that use the same API key and both have an Agent called `default` share a bank. Set `bank_id` to keep them apart.

## Behaviour worth knowing

- Saving runs in the background and Hindsight processes it asynchronously, so a new memory can take a little while to become searchable.
- If the server is unreachable, replies continue without memory. A reply waits at most `request_timeout` seconds for automatic recall, the client's retries included.
- A save that fails on a network error, a rate limit or a server error is retried twice. Other errors, such as a wrong API key, are not retried. Either way it then shows as a failed memory task and is not queued for later.
- To avoid saving a message twice, the ids of saved messages are kept in `<QwenPaw working dir>/plugin-state/memory-hindsight/`.

## Source

- GitHub: [`hindsight-integrations/qwenpaw`](https://github.com/hindsightai/hindsight/tree/main/hindsight-integrations/qwenpaw)
