import { describe, expect, it } from "vitest";

import type { ChannelStatus } from "../src/core/channel";
import { buildDiagnostics, originOf, scrub } from "../src/core/diagnostics";

const NOW = new Date("2026-12-15T22:00:00Z");
const KEY = "otc_live_0123456789abcdef0123456789abcdef";
const facts = { server: "https://example.test", feed: "ok" };

function text(status: ChannelStatus, extra: { feed?: string; known?: boolean } = {}): string {
  return buildDiagnostics({
    status,
    facts: extra.known === false ? null : { ...facts, feed: extra.feed ?? facts.feed },
    build: "0.1.0",
    site: "sleeper",
    now: NOW,
  });
}

describe("originOf", () => {
  it("keeps scheme, host and port only", () => {
    expect(originOf("https://user:pw@example.test:8443/a/b?token=1#x")).toBe(
      "https://example.test:8443",
    );
  });
  it("does not echo an address it can't read", () => {
    expect(originOf("not an address with secret")).toBe("(not a valid address)");
  });
});

describe("buildDiagnostics", () => {
  it("names the build, page, server and feed", () => {
    const out = text({ phase: "open" });
    expect(out).toContain("build: 0.1.0");
    expect(out).toContain("page: sleeper");
    expect(out).toContain("server: https://example.test");
    expect(out).toContain("picks feed: ok");
    expect(out).toContain("2026-12-15T22:00:00.000Z");
  });

  it.each([
    [1006, "internet"],
    [4429, "Too many tries"],
    [4503, "Sleeper"],
    [4408, "slow"],
  ])("explains close code %s", (code, words) => {
    const out = text({ phase: "waiting", attempt: 3, retryInMs: 1000, why: "", code });
    expect(out).toContain(`close code: ${code}`);
    expect(out).toContain(words);
    expect(out).toContain("try 3");
  });

  it("reports a stopped channel with its reason", () => {
    const out = text({ phase: "stopped", reason: "unauthorized", detail: "bad key" });
    expect(out).toContain("stopped (unauthorized)");
    expect(out).toContain("detail: bad key");
  });

  it("says when the extension has not reported yet, and when the feed failed", () => {
    expect(text({ phase: "idle" }, { known: false })).toContain("has not said yet");
    expect(text({ phase: "idle" }, { feed: "Sleeper answered 503" })).toContain(
      "picks feed: Sleeper answered 503",
    );
  });

  it("never includes a key, even one a server's reason text carries", () => {
    const out = text({
      phase: "waiting",
      attempt: 1,
      retryInMs: 1000,
      why: `rejected Bearer ${KEY} and ${KEY}`,
      code: 1008,
    });
    expect(out).not.toContain(KEY);
    expect(out).not.toContain("0123456789abcdef");
  });
});

describe("the real server's address", () => {
  it("is kept whole in the report (it is the line that finds a wrong address)", () => {
    const out = buildDiagnostics({
      status: { phase: "open" },
      facts: { server: "https://ontheclock-production.up.railway.app", feed: "ok" },
      build: "0.1.0",
      site: "espn",
      now: NOW,
    });
    expect(out).toContain("server: https://ontheclock-production.up.railway.app");
    expect(out).toContain("page: espn");
  });

  it("shows what the server said, and a stop's detail, with keys cut out", () => {
    const waiting = text({
      phase: "waiting",
      attempt: 1,
      retryInMs: 1,
      why: "going away",
      code: 1001,
    });
    expect(waiting).toContain("server said: going away");
    expect(text({ phase: "stopped", reason: "refused", detail: `no ${KEY}` })).toContain(
      "detail: no [removed]",
    );
    expect(text({ phase: "stopped", reason: "refused", detail: "" })).toContain("detail: (none)");
  });
});

describe("scrub", () => {
  it("removes bearer headers and long token-like runs but leaves words", () => {
    expect(scrub("Authorization: Bearer abc.def")).toBe("Authorization: Bearer [removed]");
    expect(scrub(`key ${KEY} end`)).toBe("key [removed] end");
    expect(scrub("Can't reach the server")).toBe("Can't reach the server");
  });
});
