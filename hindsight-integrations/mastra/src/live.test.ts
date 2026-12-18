import { Agent } from "@mastra/core/agent";
import { Memory } from "@mastra/memory";
import { InMemoryStore } from "@mastra/core/storage";
import { HindsightClient } from "@vectorize-io/hindsight-client";
import { MockLanguageModelV3 } from "ai/test";
import { afterAll, describe, expect, it, vi } from "vitest";
import { HindsightProcessor } from "./index.js";

// A real Mastra agent (mock model) against a real Hindsight server (0.9.1+) with an LLM:
//   HINDSIGHT_LIVE_URL=http://localhost:8888 npm test
const apiUrl = process.env.HINDSIGHT_LIVE_URL;

describe.skipIf(!apiUrl)("live Hindsight server", () => {
  const bank = `mastra-live-test-${Date.now()}`;
  const client = new HindsightClient({
    baseUrl: apiUrl ?? "",
    apiKey: process.env.HINDSIGHT_API_KEY,
  });
  const model = new MockLanguageModelV3({
    doGenerate: async () => ({
      content: [{ type: "text", text: "Understood." }],
      finishReason: { unified: "stop", raw: "stop" },
      usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } },
      warnings: [],
    }),
  });
  const onError = vi.fn();
  const hindsight = new HindsightProcessor({
    client,
    bankId: bank,
    retain: { async: false },
    timeoutMs: 120_000,
    onError,
  });
  const agent = new Agent({
    id: "live",
    name: "live",
    instructions: "You are helpful.",
    model,
    memory: new Memory({ storage: new InMemoryStore() }),
    inputProcessors: [hindsight],
    outputProcessors: [hindsight],
  });

  afterAll(async () => {
    await client.deleteBank(bank);
  });

  it("appends a thread's turns to one document and recalls them in another thread", async () => {
    const first = { resource: "ada", thread: "first" };
    await agent.generate("My name is Ada and I keep bees in Lisbon.", { memory: first });
    await agent.generate("My favourite bee is the buff-tailed bumblebee.", { memory: first });

    const document = await fetch(
      `${apiUrl}/v1/default/banks/${bank}/documents/mastra%3Afirst`,
      process.env.HINDSIGHT_API_KEY
        ? { headers: { Authorization: `Bearer ${process.env.HINDSIGHT_API_KEY}` } }
        : undefined
    ).then((response) => response.json());
    expect(
      JSON.parse(document.original_text).map((message: { role: string }) => message.role)
    ).toEqual(["user", "assistant", "user", "assistant"]);

    await agent.generate("Where do I keep my bees?", {
      memory: { resource: "ada", thread: "second" },
    });

    const prompt = JSON.stringify(model.doGenerateCalls.at(-1)!.prompt);
    expect(prompt).toContain("<hindsight_memory>");
    expect(prompt).toContain("Lisbon");
    expect(onError).not.toHaveBeenCalled();
  }, 300_000);
});
