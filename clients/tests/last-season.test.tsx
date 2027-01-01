/** An ESPN league as its last season ended (#3044): chosen in Practice and Scouting once its
 * newer read has run out, never offered elsewhere, and deleted alone on the account page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LastSeasons } from "../src/account/LastSeasons";
import type { AccountFetch } from "../src/account/load";
import type { ScoutingReport } from "../src/core/api.gen";
import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import { LeagueBar } from "../src/site/LeagueBar";
import { lastSeasonLine } from "../src/site/last-season";
import { loadSetup } from "../src/site/league-setup";
import REPORT_JSON from "./fixtures/scouting-report.json";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const READ = "2027-01-05T03:00:00Z";
const NOW = Date.parse("2027-06-20T12:00:00Z");
const LINE =
  "Your league as it was on January 5. Open it on ESPN after it is renewed to bring it up to date.";
const LEAGUE = {
  leagueId: "123456",
  name: "Harbor Lights",
  season: 2026,
  teams: 10,
  draftType: "snake",
  yourTeam: "Slow Boats",
  draftSlot: null,
  scoring: "half",
  tePremium: 0,
  passTd: 4,
  slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 },
  budget: null,
  draftDate: null,
  drafted: true,
  readAgeSeconds: (NOW - Date.parse(READ)) / 1000,
  lastSeason: true,
};

const answer = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function memory(source: unknown) {
  const data: Record<string, string> = {
    "ontheclock.setup.v1": JSON.stringify({ source }),
  };
  return {
    getItem: (key: string) => data[key] ?? null,
    setItem: (key: string, value: string) => void (data[key] = value),
  };
}

/** A server that has nothing newer than last season; `last` answers for those. */
function server(last: () => ReturnType<typeof answer> = () => answer(200, [LEAGUE])) {
  return vi.fn((url: string, init?: { method?: string }) => {
    if (url.endsWith("/practice/last-season")) return last();
    if (url.includes("/scouting"))
      return answer(200, { ...REPORT_JSON, platform: "espn", readAt: READ, lastSeason: true });
    if (init?.method === "POST") return answer(422, { detail: "stop here" });
    return answer(200, []);
  });
}

const asked = (fetch: ReturnType<typeof server>) => fetch.mock.calls.map(([url]) => url);

function practice(fetch: ReturnType<typeof server>, id = LEAGUE.leagueId) {
  vi.useFakeTimers({ now: NOW, toFake: ["Date"] });
  render(
    <PracticeApp
      serverUrl="https://otc.example"
      storage={memory({ kind: "espn", id })}
      fetch={fetch as unknown as PracticeFetch}
      createClient={() => ({
        start: () => undefined,
        stop: () => undefined,
        retry: () => undefined,
      })}
    />,
  );
}

describe("the line", () => {
  it("gives the server's day whatever the clock here says", () => {
    expect(lastSeasonLine(READ)).toBe(LINE);
    expect(lastSeasonLine(Date.parse(READ))).toBe(LINE);
  });
});

describe("Practice", () => {
  it("practices in the league as last season ended, and says its date", async () => {
    const fetch = server();
    practice(fetch);
    expect(await screen.findByText(LINE)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Start/ }));
    await waitFor(() => expect(fetch.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true));
    const post = fetch.mock.calls.find(([, i]) => i?.method === "POST")?.[1] as { body: string };
    expect((JSON.parse(post.body) as { espnLeague: string }).espnLeague).toBe(LEAGUE.leagueId);
  });

  it.each([
    ["none is kept", () => answer(200, [])],
    ["an older server doesn't know the question", () => answer(404, { detail: "Not Found" })],
  ])("asks to open the league on ESPN when %s", async (_, last) => {
    practice(server(last));
    await waitFor(() => expect(document.body.textContent).toContain("on ESPN"));
    expect(screen.queryByText(LINE)).toBeNull();
  });

  it("does not ask when the league's newer read is there", async () => {
    const fetch = server();
    fetch.mockImplementation((url: string) =>
      answer(200, url.endsWith("/espn-leagues") ? [{ ...LEAGUE, lastSeason: false }] : []),
    );
    practice(fetch);
    await screen.findByRole("button", { name: /^Start/ });
    await waitFor(() => expect(asked(fetch).some((u) => u.endsWith("/espn-leagues"))).toBe(true));
    expect(asked(fetch).some((url) => url.endsWith("/last-season"))).toBe(false);
    expect(screen.queryByText(LINE)).toBeNull();
  });
});

describe("Scouting", () => {
  function scouting(report: Partial<ScoutingReport>) {
    const fetch = vi.fn((url: string) =>
      url.includes("/scouting")
        ? answer(200, { ...REPORT_JSON, platform: "espn", readAt: READ, ...report })
        : answer(200, []),
    );
    render(
      <ScoutingApp
        serverUrl="https://otc.example"
        storage={memory({ kind: "espn", id: LEAGUE.leagueId })}
        fetch={fetch as never}
        now={() => NOW}
      />,
    );
  }

  it("says the date in place of the age of the read", async () => {
    scouting({ lastSeason: true });
    expect(await screen.findByText(LINE)).toBeTruthy();
    expect(screen.queryByText(/Sent by the extension/)).toBeNull();
  });

  it("keeps the usual words for a newer read", async () => {
    scouting({ lastSeason: false });
    expect(await screen.findByText(/Sent by the extension/)).toBeTruthy();
    expect(screen.queryByText(LINE)).toBeNull();
  });
});

describe("choosing the league", () => {
  function bar(lastSeason: boolean) {
    const fetch = server();
    const storage = memory({ kind: "manual" });
    render(
      <LeagueBar
        setup={loadSetup(storage)}
        onChange={() => undefined}
        storage={storage}
        serverUrl="https://otc.example"
        token="otc_key-0123456789abcdef"
        fetch={fetch as never}
        lastSeason={lastSeason}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    return fetch;
  }

  it("offers it where the page can use it", async () => {
    bar(true);
    const use = await screen.findByRole("button", { name: /Harbor Lights/ });
    expect(use.textContent).toContain("as last season ended");
  });

  it("does not offer or ask for it on any other page", async () => {
    const fetch = bar(false);
    await waitFor(() => expect(asked(fetch).some((u) => u.endsWith("/espn-leagues"))).toBe(true));
    expect(asked(fetch).some((url) => url.endsWith("/last-season"))).toBe(false);
    expect(screen.queryByText(/Harbor Lights/)).toBeNull();
  });
});

describe("the account page", () => {
  const KEPT = [{ league: "a".repeat(64), name: "Harbor Lights", season: 2026, readAt: READ }];

  function section(remove: () => ReturnType<typeof answer>, list = () => answer(200, KEPT)) {
    const onChange = vi.fn();
    const fetch = vi.fn<AccountFetch>((_, init) => (init.method === "DELETE" ? remove() : list()));
    render(<LastSeasons serverUrl="https://x.test" token="t" fetch={fetch} onChange={onChange} />);
    return { fetch, onChange };
  }

  it.each([204, 404])("deletes one league's copy (%i)", async (status) => {
    const { fetch, onChange } = section(() => answer(status, null));
    fireEvent.click(await screen.findByRole("button", { name: "Delete Harbor Lights" }));
    expect((await screen.findByRole("status")).textContent).toBe("Harbor Lights is deleted.");
    expect(screen.queryByRole("button")).toBeNull();
    expect(onChange).toHaveBeenCalledOnce();
    expect(fetch.mock.lastCall?.[0]).toBe(
      `https://x.test/api/v1/last-season/${KEPT[0]?.league ?? ""}`,
    );
  });

  it("keeps the league on the list and says why when it could not", async () => {
    const { onChange } = section(() => answer(503, { detail: "Try again in a moment." }));
    fireEvent.click(await screen.findByRole("button", { name: "Delete Harbor Lights" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Try again in a moment.");
    expect(screen.getByRole("button", { name: "Delete Harbor Lights" })).toBeTruthy();
    expect(onChange).not.toHaveBeenCalled();
  });

  it.each([
    ["there is none", 200, []],
    ["the read fails", 503, { detail: "no" }],
    ["the answer isn't a list", 200, {}],
  ])("shows nothing when %s", async (_, status, body) => {
    const { fetch } = section(
      () => answer(204, null),
      () => answer(status, body),
    );
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await Promise.resolve();
    expect(document.querySelector("section")).toBeNull();
  });
});
