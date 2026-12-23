# @vectorize-io/hindsight-mastra

Long-term memory for [Mastra](https://mastra.ai) agents, powered by [Hindsight](https://github.com/hindsightai/hindsight). A Mastra processor recalls relevant memories before the model call and retains the conversation turn after it — the model does not have to call any memory tool.

## Installation

```bash
npm install @vectorize-io/hindsight-mastra
```

Requires `@mastra/core` 1.38.0 or newer and Node.js 22.13 or newer.

## Quick start

```bash
export HINDSIGHT_API_KEY=hsk_...                 # Hindsight Cloud
# or: export HINDSIGHT_API_URL=http://localhost:8888  # self-hosted
```

```typescript
import { Agent } from "@mastra/core/agent";
import { Memory } from "@mastra/memory";
import { HindsightProcessor } from "@vectorize-io/hindsight-mastra";

const hindsight = new HindsightProcessor({
  // One bank per user
  bankId: ({ resourceId }) => resourceId && `user-${resourceId}`,
});

export const agent = new Agent({
  id: "assistant",
  name: "Assistant",
  instructions: "You are a helpful assistant.",
  model: "openai/gpt-4o-mini",
  memory: new Memory(), // your existing Mastra memory and storage
  inputProcessors: [hindsight], // recall
  outputProcessors: [hindsight], // retain
});

await agent.generate("Remember that I prefer metric units.", {
  memory: { resource: "ada", thread: "thread-1" },
});
```

Add the same instance to both lists. Put it **last** in `outputProcessors`, so a turn that an earlier guardrail rejects is never stored.

## How it works

| When                  | What happens                                                                                                                           |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Before the model call | The newest user message is used to recall memories, which are added as a system message. Once per run, however many tool steps follow. |
| After the run         | The user message and the assistant's reply are retained. A run paused for tool approval is retained once it is resumed and finishes.   |

This sits alongside Mastra's own memory: Mastra keeps the thread history, Hindsight keeps what was learned across threads. Recalled memories are not written into the Mastra thread.

A Hindsight error or timeout never fails the run. It is passed to `onError`, which logs a warning by default.

## Choosing the bank

`bankId` decides who can recall what. A string is **one bank shared by everyone** who talks to the agent. For per-user memory pass a function; it receives `{ resourceId, threadId, requestContext }`, and returning nothing turns memory off for that run.

`resourceId` and `threadId` come from the reserved request context keys `MASTRA_RESOURCE_ID_KEY` and `MASTRA_THREAD_ID_KEY` when set, and otherwise from the run's `memory` option. In a server, set the reserved keys from the authenticated user so a client cannot choose someone else's bank.

The `memory` option only reaches processors when the agent has Mastra memory configured. Without it, set the keys yourself:

```typescript
import { MASTRA_RESOURCE_ID_KEY, RequestContext } from "@mastra/core/request-context";

const requestContext = new RequestContext();
requestContext.set(MASTRA_RESOURCE_ID_KEY, user.id);
await agent.generate("Hello", { requestContext });
```

## Options

| Option      | Default                                   | Description                                                                              |
| ----------- | ----------------------------------------- | ---------------------------------------------------------------------------------------- |
| `bankId`    | required                                  | Bank id, or a function returning one                                                     |
| `apiUrl`    | `HINDSIGHT_API_URL`, then Hindsight Cloud | Hindsight server                                                                         |
| `apiKey`    | `HINDSIGHT_API_KEY`                       | Required for Hindsight Cloud                                                             |
| `client`    |                                           | An existing `HindsightClient`, instead of `apiUrl`/`apiKey`                              |
| `recall`    |                                           | `false` to disable, or `{ budget, maxTokens, types, tags, tagsMatch }` (`'mid'`, `1024`) |
| `retain`    |                                           | `false` to disable, or `{ tags, metadata, context, async, appendToThreadDocument }`      |
| `timeoutMs` | `15000`                                   | Timeout for each Hindsight call                                                          |
| `onError`   | `console.warn`                            | `(error, phase)` where phase is `'recall'` or `'retain'`                                 |

With a thread id, all turns of the thread are appended to one Hindsight document (`mastra:<threadId>`). Appending needs Hindsight 0.9.1 or newer with document text storage, which is on by default. Older servers can lose turns appended in quick succession, so the processor checks the server's version and stores each turn as a separate document on them (also while the version cannot be read, or when a custom `client` has no `getVersion`). Set `retain: { appendToThreadDocument: false }` to store each turn separately.

Recalled and retained content is text only: files, images and tool results are not stored.

## Development

```bash
npm install
npm test
npm run build
# also run the test against a real Hindsight server
HINDSIGHT_LIVE_URL=http://localhost:8888 npm test
```

## License

MIT
