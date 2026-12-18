/**
 * The repository's `origin`, for the `{gitOwner}`, `{gitRepoFullName}` and `{repoUrl}` template
 * placeholders (#7597). `{gitProject}` is the checkout's directory name, so `acme/tools` and
 * `example/tools` both tag as `project:tools`; the remote tells them apart.
 *
 * A remote URL can carry a credential (`https://user:token@host/...`). Only the parsed pieces leave
 * this file, and none of them contains the user info, the query or the fragment, so a token can
 * never reach a tag, metadata value or bank id.
 */
import { execFileSync } from "node:child_process";

export interface RepoRemote {
  /** Owner or namespace, e.g. `acme` (GitLab subgroups included: `group/sub`). */
  owner: string;
  /** `<owner>/<name>`, e.g. `acme/tools`, without a trailing `.git`. */
  fullName: string;
  /** The remote URL without user info, query or fragment. */
  url: string;
}

/** Parse a remote URL; null for one that names no owner (a local path, a bare host). */
export function parseRemoteUrl(raw: string): RepoRemote | null {
  const trimmed = raw.trim().replace(/[?#].*$/, "");
  let url: string;
  let path: string;
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed)) {
    let u: URL;
    try {
      u = new URL(trimmed);
    } catch {
      return null;
    }
    url = `${u.protocol}//${u.host}${u.pathname}`;
    path = u.pathname;
  } else {
    // scp-like `[user@]host:path`. A colon after a slash is a local path, not a host.
    const scp = /^(?:[^@/]+@)?([^:/]+):(.+)$/.exec(trimmed);
    if (!scp) return null;
    url = `${scp[1]}:${scp[2]}`;
    path = scp[2];
  }
  const parts = path
    .replace(/\.git\/?$/, "")
    .split("/")
    .filter(Boolean);
  if (parts.length < 2) return null;
  return { owner: parts.slice(0, -1).join("/"), fullName: parts.join("/"), url };
}

/**
 * `origin` of the repository at `dir`: null when git ran and there is no such remote (or `dir` is
 * not a repository). Throws when git itself could not be run, so bank naming can refuse to guess
 * rather than silently send a session to a bank named `unknown` (see BankResolutionError).
 */
export function gitOrigin(dir: string): RepoRemote | null {
  let out: string;
  try {
    out = execFileSync("git", ["-C", dir, "remote", "get-url", "origin"], {
      encoding: "utf8",
      timeout: 5000,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
  } catch (error) {
    // A non-zero exit is git's answer ("No such remote", "not a git repository"); anything else
    // (spawn failure, timeout) is no answer at all.
    if (typeof (error as { status?: unknown }).status === "number") return null;
    throw error;
  }
  return parseRemoteUrl(out);
}
