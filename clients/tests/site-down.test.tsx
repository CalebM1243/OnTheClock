// A failed read names the site it couldn't reach (#1360, item 3).
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { errorText } from "../src/core/words";
import { loadAdvice, loadUserLeagues, SLEEPER_DOWN } from "../src/league/load";
import { Freshness } from "../src/league/keep-current";
import { loadScouting } from "../src/scouting/load";
import { ProblemRow } from "../src/site/Problem";
import { siteDown, siteWhy } from "../src/site/problem-words";

afterEach(cleanup);

const SERVER = "https://draft.example";
const SAID = "Sleeper isn't answering right now. Try again in a minute.";
const answering = (status: number, detail: string) => () =>
  Promise.resolve({ status, json: () => Promise.resolve({ detail }) });

describe("a 503 that names a site", () => {
  it.each([
    ["Sleeper isn't answering right now. Try again in a minute.", SAID],
    ["Sleeper is unavailable: timed out", SAID],
    ["ESPN is unavailable", "ESPN isn't answering right now. Try again in a minute."],
  ])("is said by name: %s", (detail, words) => {
    expect(siteDown(503, detail)).toBe(words);
    expect(siteWhy(words)).toMatch(/^We can't reach (Sleeper|ESPN) right now\.$/);
  });

  it("is left alone where it names none, or isn't a 503", () => {
    expect(siteDown(503, "The advice took too long")).toBeNull();
    expect(siteDown(502, "Sleeper is unavailable")).toBeNull();
    expect(siteDown(503, undefined)).toBeNull();
    expect(siteWhy(errorText(503))).toBeUndefined();
  });

  it("is what a League page's read says, and it can be tried again", async () => {
    const got = await loadAdvice(answering(503, SAID), SERVER, "", "123", "me");
    expect(got).toEqual({ kind: "problem", message: SAID, retry: true });
  });

  it("leaves a 503 of our own as it was", async () => {
    const got = await loadAdvice(answering(503, "Not ready"), SERVER, "", "123", "me");
    expect(got).toEqual({ kind: "problem", message: errorText(503), retry: true });
  });

  it("leaves a page's own words for Sleeper as they are", async () => {
    const got = await loadUserLeagues(answering(503, SAID), SERVER, "", "me");
    expect(got).toEqual({ kind: "problem", message: SLEEPER_DOWN });
  });

  it("is said by the scouting report", async () => {
    const got = await loadScouting(answering(503, SAID), SERVER, "", "123");
    expect(got).toEqual({ kind: "problem", message: SAID });
  });

  it("is said over a kept answer", () => {
    const read = { arrivedAt: 0, checking: false, failed: true, site: siteWhy(SAID), refresh() {} };
    render(<Freshness read={read} what="a newer lineup" />);
    const said = screen.getByRole("alert").textContent;
    expect(said).toMatch(/^We can't reach Sleeper right now\. This one is from \d+:\d\d [AP]M\./);
  });

  it("is said where one part of a page didn't load", () => {
    render(<ProblemRow part="Waiver moves" message={SAID} onRetry={() => undefined} />);
    expect(screen.getByRole("alert").textContent).toContain(
      "Waiver moves didn't load. We can't reach Sleeper right now.",
    );
  });
});
