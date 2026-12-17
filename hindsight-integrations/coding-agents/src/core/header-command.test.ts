import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { commandHeaders } from "./header-command";

describe("commandHeaders", () => {
  it("is off when no command is configured", () => {
    expect(commandHeaders(undefined)).toBeUndefined();
    expect(commandHeaders({})).toBeUndefined();
  });

  it("runs each command once, then again only on refresh", async () => {
    const file = join(mkdtempSync(join(tmpdir(), "hdrcmd-")), "token");
    writeFileSync(file, "first\n");
    const provider = commandHeaders({ "cf-access-token": `cat '${file}'` })!;
    expect(await provider(false)).toEqual({ "cf-access-token": "first" });
    writeFileSync(file, "second\n");
    expect(await provider(false)).toEqual({ "cf-access-token": "first" }); // cached
    expect(await provider(true)).toEqual({ "cf-access-token": "second" });
  });

  it("keeps the last good value when the command starts failing", async () => {
    const file = join(mkdtempSync(join(tmpdir(), "hdrcmd-")), "token");
    writeFileSync(file, "good\n");
    const provider = commandHeaders({ "cf-access-token": `cat '${file}' && rm '${file}'` })!;
    expect(await provider(false)).toEqual({ "cf-access-token": "good" });
    expect(await provider(true)).toEqual({ "cf-access-token": "good" }); // file gone: cat fails
  });

  it("leaves the header out when the command never worked", async () => {
    const provider = commandHeaders({ "cf-access-token": "exit 1", "x-other": "printf ''" })!;
    expect(await provider(false)).toEqual({});
  });
});
