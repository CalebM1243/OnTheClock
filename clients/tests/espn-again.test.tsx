/** What an ESPN league shows once its last visit is too old, and how old its numbers say
 * they are while it isn't. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EspnAgain, espnOldOf } from "../src/league/EspnAgain";
import { Since, type Fresh } from "../src/league/keep-current";
import { scoresMissing } from "../src/league/lineup-words";
import { keepOpenedEspnLeague } from "../src/league/espn-choice";
import { ESPN_CHOICE_KEY } from "../src/league/load";
import { espnTradeVisit } from "../src/league/TradeAnalyzer";
import type { TradeLeagueOut } from "../src/core/api.gen";
import { ESPN_EXPIRED, ESPN_REOPEN, EXPIRED_VISIT, failure } from "../src/league/load";
import { Stale } from "../src/league/Stale";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const again = (phone: boolean, leagueId: string | null = "123", onAgain = vi.fn()) => {
  const view = render(<EspnAgain why="week" leagueId={leagueId} onAgain={onAgain} phone={phone} />);
  return { ...view, onAgain };
};

describe("an ESPN league whose last visit is too old", () => {
  it("knows which answers mean that, and no others", () => {
    expect(espnOldOf(ESPN_REOPEN)).toBe("week");
    expect(espnOldOf(ESPN_EXPIRED)).toBe("expired");
    expect(espnOldOf(EXPIRED_VISIT)).toBe("expired");
    expect(espnOldOf("This isn't ready yet. Try again soon.")).toBeNull();
  });

  it("a visit that ran out is old, not broken", () => {
    expect(failure(410, "", "none")).toEqual({ kind: "stale", message: ESPN_EXPIRED });
  });

  it("on a computer opens the league on ESPN beside this page", () => {
    const { onAgain } = again(false);
    const open = screen.getByRole("link", { name: "Open my league on ESPN" });
    expect(open.getAttribute("href")).toBe("https://fantasy.espn.com/football/team?leagueId=123");
    expect(open.getAttribute("target")).toBe("_blank");
    expect(open.getAttribute("rel")).toContain("noopener");
    fireEvent.click(screen.getByRole("button", { name: "Look again" }));
    expect(onAgain).toHaveBeenCalledTimes(1);
  });

  it.each([null, "javascript:alert(1)"])("without a league number (%s) opens ESPN itself", (id) => {
    again(false, id);
    expect(screen.getByRole("link").getAttribute("href")).toBe(
      "https://fantasy.espn.com/football/",
    );
  });

  it("on a phone shares the league's link for the computer", async () => {
    const share = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { userAgent: "iPhone", share });
    again(true);
    expect(screen.queryByRole("link")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Send the link to my computer" }));
    await screen.findByText("Link shared.");
    expect(share).toHaveBeenCalledWith({
      title: "My league on ESPN",
      url: "https://fantasy.espn.com/football/team?leagueId=123",
    });
  });

  it("says the extension may need signing in only after a look that brought nothing new", () => {
    const words = /Nothing new came\. The extension may need you to sign in again/;
    vi.useFakeTimers({ toFake: ["Date"] });
    const first = again(false);
    expect(document.body.textContent).not.toMatch(words);
    fireEvent.click(screen.getByRole("button", { name: "Look again" }));
    first.unmount(); // the look takes the page away
    again(false).unmount();
    again(false);
    expect(document.body.textContent).toMatch(words);
    cleanup();
    again(false, "456"); // another league was not looked at
    expect(document.body.textContent).not.toMatch(words);
    cleanup();
    vi.setSystemTime(Date.now() + 11 * 60_000);
    again(false); // long after: first sight again
    expect(document.body.textContent).not.toMatch(words);
  });

  it("on a phone says the extension is on the computer", () => {
    again(true).unmount();
    sessionStorage.setItem("otc-espn-looked:123", String(Date.now()));
    again(true);
    expect(document.body.textContent).toContain("The extension on your computer may need you");
  });

  it("looks again by itself when the person comes back", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const { onAgain } = again(false);
    vi.setSystemTime(Date.now() + 10_000);
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(onAgain).toHaveBeenCalledTimes(1));
  });

  it("speaks of a season that may be over only from January to summer", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2027, 9, 12));
    const october = again(false).container.textContent;
    cleanup();
    vi.setSystemTime(new Date(2028, 0, 12));
    const january = again(false).container.textContent;
    expect(october).not.toContain("season is over");
    expect(january).toContain("If your season is over, there is nothing left to do.");
  });

  it("other calm answers keep their own words", () => {
    render(<Stale message="Not ready." onAgain={() => undefined} />);
    expect(screen.getByText("Not ready.")).toBeTruthy();
    expect(screen.queryByRole("heading")).toBeNull();
  });
});

describe("how old an ESPN league's numbers say they are", () => {
  const NOW = new Date(2027, 9, 10, 14, 45).getTime();
  const VISIT = new Date(2027, 9, 10, 10, 55).toISOString();
  const read: Fresh = {
    arrivedAt: NOW,
    checking: false,
    again: true,
    failed: false,
    refresh: () => undefined,
  };
  const words = (node: preact.JSX.Element) => render(node).container.textContent;

  it("is the visit's time, not the time we were asked", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    expect(words(<Since read={read} at={VISIT} now={NOW} visit={VISIT} />)).toBe(
      " · from ESPN 4 h ago",
    );
  });

  it("other leagues still say when they were checked", () => {
    expect(words(<Since read={read} at={VISIT} now={NOW} />)).toBe(" · checked just now");
  });

  it("says once what the scores leave out", () => {
    const live = {
      points: 71.4,
      opponentPoints: 0,
      left: 4,
      opponentLeft: 6,
      rough: false,
      unscored: true,
      ended: true,
      known: true,
      asOf: VISIT,
    };
    expect(scoresMissing(live)).toBe(
      "Games have started since your league was last read on ESPN (Sun 10:55 AM), so their scores " +
        "aren't in these numbers. Open the league on ESPN on your computer to see them.",
    );
    expect(scoresMissing({ ...live, unscored: false, ended: false })).toBe("");
    expect(scoresMissing(null)).toBe("");
  });
});

describe("what an ESPN league keeps between visits", () => {
  it("keeps the number of a league opened by itself, and never over a choice", () => {
    const kept = new Map<string, string>();
    const store = {
      getItem: (key: string) => kept.get(key) ?? null,
      setItem: (key: string, value: string) => void kept.set(key, value),
    };
    keepOpenedEspnLeague(store, "123");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("123");
    keepOpenedEspnLeague(store, "456");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("123");
    const full = { getItem: () => null, setItem: () => void JSON.parse("full") };
    expect(() => keepOpenedEspnLeague(full, "123")).not.toThrow();
  });

  it("says when Trades' teams are from, once that is a day back", () => {
    const at = new Date(2027, 9, 10, 10, 55).toISOString();
    const league = { projectionsAt: at } as TradeLeagueOut;
    const soon = new Date(2027, 9, 10, 20, 0).getTime();
    const later = new Date(2027, 9, 12, 9, 0).getTime();
    expect(espnTradeVisit(league, "espn", later)).toBe(
      "Teams and records are from your last visit to ESPN (Sun 10:55 AM).",
    );
    expect(espnTradeVisit(league, "espn", soon)).toBe("");
    expect(espnTradeVisit(league, "sleeper", later)).toBe("");
    expect(espnTradeVisit({ ...league, projectionsAt: null }, "espn", later)).toBe("");
  });
});
