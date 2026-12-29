import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftRewindOut, RewindDraftOut, RewindTotalsOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { RewindApp, RewindView } from "../src/rewind/RewindApp";
import {
  heldOn,
  loadDrafts,
  loadRewind,
  loadSeasons,
  looksLikeDraft,
  looksLikeRewind,
  percent,
  place,
  signed,
  validUsername,
  type RewindFetch,
} from "../src/rewind/load";

afterEach(cleanup);

const SERVER = "https://otc.example";
const DRAFT = "1250000000000000001";
const SLEEPER = { site: "sleeper", draftId: DRAFT, season: "2025" } as const;

function totals(lineups: string, gain: number): RewindTotalsOut {
  return {
    lineups,
    weeks: 17,
    realPoints: 1500,
    advisedPoints: 1500 + gain,
    gain,
    gainPerWeek: gain / 17,
    realPlace: 6,
    advisedPlace: 3,
    realWinRate: 0.48,
    advisedWinRate: 0.55,
    realPlayoffs: 0.4,
    advisedPlayoffs: 0.61,
    realTitle: 0.06,
    advisedTitle: 0.12,
  };
}

const player = (id: string, points: number, value: number | null) => ({
  playerId: id,
  name: `Player ${id}`,
  position: "RB" as const,
  nflTeam: "KC",
  seasonPoints: points,
  adviceValue: value,
});

const REWIND: DraftRewindOut = {
  season: "2025",
  week: "2025-W35",
  teams: 12,
  rounds: 2,
  seat: 4,
  strategy: "advice",
  oddsNote: null,
  scoring: "weekly",
  substitutions: 1,
  gone: 0,
  fellBack: 0,
  totals: {
    wire: totals("wire", 51),
    projected: totals("projected", 40),
    best: totals("best", -17),
  },
  picks: [
    {
      pickNo: 4,
      round: 1,
      real: player("a", 210, 150),
      advised: player("a", 210, 150),
      agreed: true,
      valueGap: 0,
    },
    {
      pickNo: 21,
      round: 2,
      real: player("b", 80, 60),
      advised: player("c", 160, 72.5),
      agreed: false,
      valueGap: 12.5,
    },
  ],
};

const DRAFTS: RewindDraftOut[] = [
  {
    draftId: DRAFT,
    season: "2025",
    name: "Made-up league",
    startedAt: 1756252800000,
    week: "2025-W35",
    draftType: "snake",
    mock: false,
    teams: 12,
    rounds: 15,
    problem: null,
  },
  {
    draftId: "99",
    season: "2025",
    name: null,
    startedAt: 1754438400000,
    week: "2025-W32",
    draftType: "snake",
    mock: true,
    teams: 10,
    rounds: 15,
    problem: "Held before the projections we have (late August).",
  },
];

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answering(
  routes: Record<string, { status: number; body: unknown }>,
  seen: string[] = [],
): RewindFetch {
  return (url, init) => {
    seen.push(`${url} ${init.headers.Authorization ?? ""}`);
    const path = url.replace(SERVER, "").split("?")[0] ?? "";
    const hit = routes[path] ?? { status: 404, body: { detail: "nope" } };
    return Promise.resolve({ status: hit.status, json: () => Promise.resolve(hit.body) });
  };
}

describe("the rewind's numbers in words", () => {
  it("signs, places and dates", () => {
    expect(signed(3.04)).toBe("+3.0");
    expect(signed(-2.96)).toBe("−3.0");
    expect(signed(0.01)).toBe("0.0");
    expect(place(1)).toBe("1st");
    expect(place(2)).toBe("2nd");
    expect(place(3)).toBe("3rd");
    expect(place(11)).toBe("11th");
    expect(place(22)).toBe("22nd");
    expect(place(3.5)).toBe("3.5th");
    expect(percent(null)).toBe("–");
    expect(percent(0.615)).toBe("62%");
    expect(heldOn(1756252800000)).toBe("27 Aug 2025");
    expect(heldOn(null)).toBe("date unknown");
  });

  it("checks usernames and the server's shapes", () => {
    expect(validUsername(" caleb_1 ")).toBe(true);
    expect(validUsername("no spaces")).toBe(false);
    expect(looksLikeDraft(DRAFTS[0])).toBe(true);
    expect(looksLikeDraft({ draftId: "x1", season: "2025", problem: null })).toBe(false);
    expect(looksLikeRewind(REWIND)).toBe(true);
    expect(looksLikeRewind({ picks: [] })).toBe(false);
  });
});

describe("loading", () => {
  it("sends the key and reads the drafts", async () => {
    const seen: string[] = [];
    const fetch = answering(
      { "/api/v1/rewind/sleeper/drafts": { status: 200, body: DRAFTS } },
      seen,
    );
    const loaded = await loadDrafts(fetch, SERVER, "key-1", "caleb");
    expect(loaded).toEqual({ kind: "ok", drafts: DRAFTS });
    expect(seen).toEqual([`${SERVER}/api/v1/rewind/sleeper/drafts?user=caleb Bearer key-1`]);
  });

  it("passes the server's own words on a refusal", async () => {
    const fetch = answering({
      [`/api/v1/rewind/sleeper/${DRAFT}`]: {
        status: 422,
        body: { detail: "Rewinds cover 2025 and 2026 drafts only." },
      },
    });
    expect(await loadRewind(fetch, SERVER, "", SLEEPER, "caleb")).toEqual({
      kind: "problem",
      message: "Rewinds cover 2025 and 2026 drafts only.",
    });
  });

  it("asks for a key, says when it is slow, and refuses odd ids", async () => {
    const path = `/api/v1/rewind/sleeper/${DRAFT}`;
    const key = answering({ [path]: { status: 401, body: {} } });
    expect(await loadRewind(key, SERVER, "bad", SLEEPER, "c")).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
    const slow = answering({
      [path]: { status: 504, body: { detail: "The rewind took too long and was stopped." } },
    });
    const loaded = await loadRewind(slow, SERVER, "", SLEEPER, "c");
    expect(loaded.kind === "problem" && loaded.message).toContain("took too long");
    expect((await loadRewind(slow, SERVER, "", { ...SLEEPER, draftId: "../x" }, "c")).kind).toBe(
      "problem",
    );
    const odd = answering({ [path]: { status: 200, body: { nope: 1 } } });
    expect((await loadRewind(odd, SERVER, "", SLEEPER, "c")).kind).toBe("problem");
    const broken: RewindFetch = () => Promise.reject(new Error("offline"));
    const down = await loadDrafts(broken, SERVER, "", "c");
    expect(down.kind === "problem" && down.message).toContain("We can't connect");
  });
});

describe("the rewind view", () => {
  it("leads with the fair scoring and switches between the three", () => {
    render(<RewindView rewind={REWIND} title="Made-up league" />);
    expect(screen.getByText("+3.0")).toBeTruthy();
    expect(screen.getByText(/points a week following the advice/).textContent).toContain(
      "+51 over 17 weeks",
    );
    const best = screen.getByRole("button", { name: "Best ball (hindsight)" });
    expect(best.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(best);
    expect(best.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("−1.0")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("Playoffs40%61%");
  });

  it("says who each side took when a bar of the picks strip is pointed at or tapped", () => {
    render(<RewindView rewind={REWIND} title="Made-up league" />);
    expect(screen.getByText("Point at a bar, or tap one.")).toBeTruthy();
    expect(screen.getByText("1 of 2 picks")).toBeTruthy();
    const bars = screen.getAllByRole("button", { name: /^Pick \d+:/ });
    expect(bars).toHaveLength(2);
    fireEvent.click(bars[1]!);
    expect(
      screen.getByText("Pick 21: you took Player b, advice took Player c (edge +12.5)", {
        selector: ".otw-strip-read",
      }),
    ).toBeTruthy();
    fireEvent.click(bars[0]!);
    expect(
      screen.getByText("Pick 4: same player, Player a", { selector: ".otw-strip-read" }),
    ).toBeTruthy();
  });

  it("lists each pick, the advice's choice and its draft-day edge", () => {
    render(<RewindView rewind={REWIND} title="Made-up league" />);
    expect(screen.getByText("Same pick")).toBeTruthy();
    expect(screen.getByText("Draft-day edge +12.5")).toBeTruthy();
    expect(screen.getByText("Player c")).toBeTruthy();
    expect(screen.getByText("The advice agreed with 1 of your 2 picks.")).toBeTruthy();
    expect(screen.getByText(/same odds of who lasts/)).toBeTruthy();
  });

  it("says when it ran without odds and when the real pick was off its list", () => {
    const noOdds: DraftRewindOut = {
      ...REWIND,
      strategy: "advice-no-odds",
      oddsNote: "no pick model held out this season on the server",
      substitutions: 0,
      totals: { best: totals("best", 0) },
      picks: [
        { ...REWIND.picks[1]!, valueGap: null, real: player("b", 80, null) },
        { ...REWIND.picks[1]!, pickNo: 40, round: 3, valueGap: null },
      ],
    };
    render(<RewindView rewind={noOdds} title="Mock draft" />);
    expect(screen.queryByRole("group", { name: "How lineups are set" })).toBeNull();
    expect(screen.getByText(/without odds .*no pick model held out/)).toBeTruthy();
    expect(screen.getByText("Your pick wasn't on its list")).toBeTruthy();
    expect(screen.getByText("Your pick was well down its list")).toBeTruthy();
  });
});

describe("the page", () => {
  it("finds the drafts, greys out the ones it can't rewind, and rewinds one", async () => {
    const store = new Store();
    const fetch = answering({
      "/api/v1/rewind": { status: 200, body: ["2025"] },
      "/api/v1/rewind/sleeper/drafts": { status: 200, body: DRAFTS },
      [`/api/v1/rewind/sleeper/${DRAFT}`]: { status: 200, body: REWIND },
    });
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    fireEvent.input(await screen.findByLabelText("Sleeper username"), {
      target: { value: "caleb" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my drafts" }));
    await screen.findByText("Made-up league");
    const mock = screen.getByRole("button", { name: /Mock draft/ });
    expect((mock as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Held before the projections we have (late August).")).toBeTruthy();
    expect(store.getItem("ontheclock.rewind.user.v1")).toBe("caleb");
    fireEvent.click(screen.getByRole("button", { name: /Made-up league/ }));
    await screen.findByText("Pick by pick");
    fireEvent.click(screen.getAllByRole("button", { name: "Player b, player details" })[0]!);
    expect((await screen.findByRole("dialog")).textContent).toContain("Season80.0");
    cleanup();
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name: /Made-up league/ }));
    await screen.findByText("Pick by pick");
    fireEvent.click(screen.getByRole("button", { name: "← All my drafts" }));
    await waitFor(() => expect(screen.getByText("Your drafts")).toBeTruthy());
  });

  it("asks for the key when the server wants one and keeps it", async () => {
    const store = new Store();
    store.setItem("ontheclock.rewind.user.v1", "caleb");
    const fetch = answering({ "/api/v1/rewind/sleeper/drafts": { status: 401, body: {} } });
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    await screen.findByText(/Enter your access key to use this page/);
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "k-123" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await waitFor(() => expect(store.getItem("ontheclock.dashboard.v1")).toContain("k-123"));
  });

  it("refuses a username Sleeper can't have", async () => {
    render(<RewindApp serverUrl={SERVER} storage={new Store()} fetch={answering({})} />);
    fireEvent.input(await screen.findByLabelText("Sleeper username"), { target: { value: "a b" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my drafts" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "Sleeper usernames have no spaces. Is that your team or league name?",
    );
  });
});

describe("which seasons are ready", () => {
  it("reads the list of seasons", async () => {
    const seen: string[] = [];
    const fetch = answering({ "/api/v1/rewind": { status: 200, body: ["2025", "2026"] } }, seen);
    expect(await loadSeasons(fetch, SERVER, "k")).toEqual({
      kind: "ok",
      seasons: ["2025", "2026"],
    });
    expect(seen).toEqual([`${SERVER}/api/v1/rewind Bearer k`]);
    expect(
      await loadSeasons(answering({ "/api/v1/rewind": { status: 200, body: [] } }), SERVER, ""),
    ).toEqual({ kind: "ok", seasons: [] });
  });

  it("refuses an answer of the wrong shape and says when a key is wanted", async () => {
    const wrong = answering({ "/api/v1/rewind": { status: 200, body: { seasons: [] } } });
    expect((await loadSeasons(wrong, SERVER, "")).kind).toBe("problem");
    const numbers = answering({ "/api/v1/rewind": { status: 200, body: [2025] } });
    expect((await loadSeasons(numbers, SERVER, "")).kind).toBe("problem");
    const locked = answering({ "/api/v1/rewind": { status: 401, body: {} } });
    expect(await loadSeasons(locked, SERVER, "")).toEqual({ kind: "needs-key", wrongKey: false });
  });

  it("says no season is ready and asks for nothing", async () => {
    const seen: string[] = [];
    const store = new Store();
    store.setItem("ontheclock.rewind.user.v1", "caleb");
    const fetch = answering({ "/api/v1/rewind": { status: 200, body: [] } }, seen);
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    await screen.findByText("Replays aren't ready yet");
    expect(screen.getByText("You can practice a draft meanwhile.")).toBeTruthy();
    expect(screen.queryByLabelText("Sleeper username")).toBeNull();
    expect(screen.queryByRole("button", { name: "Find my drafts" })).toBeNull();
    expect(seen.every((one) => one.includes("/api/v1/rewind "))).toBe(true);
  });

  it("asks for the key when the list of seasons needs one", async () => {
    const fetch = answering({ "/api/v1/rewind": { status: 401, body: {} } });
    render(<RewindApp serverUrl={SERVER} storage={new Store()} fetch={fetch} />);
    expect(await screen.findByLabelText("Access key")).toBeTruthy();
    expect(screen.queryByLabelText("Sleeper username")).toBeNull();
  });

  it("still offers the form when the list of seasons can't be read", async () => {
    render(<RewindApp serverUrl={SERVER} storage={new Store()} fetch={answering({})} />);
    expect(await screen.findByLabelText("Sleeper username")).toBeTruthy();
  });

  const ESPN: RewindDraftOut = {
    draftId: "777",
    season: "2026",
    name: "Made-up ESPN league",
    startedAt: null,
    week: "2026-W36",
    draftType: "snake",
    mock: false,
    teams: 8,
    rounds: 15,
    problem: null,
  };
  const names = (): string[] =>
    [...document.querySelectorAll(".otw-draft strong")].map((one) => one.textContent ?? "");

  it("looks up the Sleeper name the League page was told, without asking again", async () => {
    const store = new Store();
    store.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "1180208371531350016", username: "caleb" }),
    );
    const seen: string[] = [];
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={answering({}, seen)} />);
    await waitFor(() => expect(seen.some((s) => s.includes("drafts?user=caleb"))).toBe(true));
    expect(screen.getByLabelText<HTMLInputElement>("Sleeper username").value).toBe("caleb");
  });

  it("lists an ESPN draft with no Sleeper username, and replays it", async () => {
    const seen: string[] = [];
    const fetch = answering(
      {
        "/api/v1/rewind": { status: 200, body: ["2026"] },
        "/api/v1/rewind/espn/drafts": { status: 200, body: [ESPN] },
        "/api/v1/rewind/espn/777/2026": {
          status: 200,
          body: { ...REWIND, notes: ["Odds are from Sleeper drafts."] },
        },
      },
      seen,
    );
    render(<RewindApp serverUrl={SERVER} storage={new Store()} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name: /Made-up ESPN league/ }));
    expect(await screen.findByText("Odds are from Sleeper drafts.")).toBeTruthy();
    expect(seen.some((one) => one.includes("sleeper/drafts"))).toBe(false);
    expect(
      screen.getByRole("link", { name: "Your best possible draft" }).getAttribute("href"),
    ).toBe("/app/hindsight/?site=espn&draft=777&season=2026");
  });

  it("puts both sites' drafts in one list, newest first, each with its site", async () => {
    const fetch = answering({
      "/api/v1/rewind": { status: 200, body: ["2025", "2026"] },
      "/api/v1/rewind/sleeper/drafts": { status: 200, body: DRAFTS.slice(0, 1) },
      "/api/v1/rewind/espn/drafts": { status: 200, body: [ESPN] },
    });
    const store = new Store();
    store.setItem("ontheclock.rewind.user.v1", "caleb");
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    await waitFor(() => expect(names()).toEqual(["Made-up ESPN league", "Made-up league"]));
    expect(document.body.textContent).toContain("ESPN · 2026");
    expect(document.body.textContent).toContain("Sleeper · 2025 · 27 Aug 2025");
  });

  it("says when the ESPN list did not load, beside Sleeper's", async () => {
    const fetch = answering({
      "/api/v1/rewind": { status: 200, body: ["2025"] },
      "/api/v1/rewind/sleeper/drafts": { status: 200, body: DRAFTS },
      "/api/v1/rewind/espn/drafts": { status: 503, body: { detail: "Try again soon." } },
    });
    const store = new Store();
    store.setItem("ontheclock.rewind.user.v1", "caleb");
    render(<RewindApp serverUrl={SERVER} storage={store} fetch={fetch} />);
    expect(await screen.findByText(/Your ESPN drafts didn't load\. Try again soon\./)).toBeTruthy();
    expect(names()).toContain("Made-up league");
  });
});
