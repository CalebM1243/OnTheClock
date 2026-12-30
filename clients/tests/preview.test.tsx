// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupPlayerOut, MatchupOut, PreviewOut, TeamScoreOut } from "../src/core/api.gen";
import { parseDeepLink } from "../src/league/deep-link";
import { copiedText, PreviewBody } from "../src/league/Preview";
import { leftData } from "../src/league/PreviewLeft";
import { threeToWatch } from "../src/league/PreviewMatchup";
import { loadPreview } from "../src/league/preview-load";
import { PreviewLink, type PreviewLinkProps } from "../src/league/PreviewLink";
import { takePreviewWish, wishPreview } from "../src/league/preview-wish";
import { previewCard, wrap } from "../src/share/preview-card";
import type { Ctx } from "../src/share/canvas";

const PREVIEW: PreviewOut = {
  week: 9,
  state: "preview",
  me: "Ferret Legion",
  them: "Crab Syndicate",
  headline: "Ferret Legion are favored by 6 over Crab Syndicate",
  sentences: ["Ferret Legion have a 66% chance to win.", "You lead the series 3 to 2."],
  chance: 0.66,
  positions: [{ position: "QB", mine: 21.4, theirs: 17.2 }],
  others: ["Newts meet Otters: Newts 101, Otters 99."],
  first: { away: "KC", home: "BUF", kickoff: "2026-11-06T01:15:00Z" },
  last: { away: "DAL", home: "NYG", kickoff: "2026-11-10T01:15:00Z" },
  madeAt: "2026-11-05T18:00:00Z",
  started: false,
  late: false,
  swapOpen: true,
};

const answer = (status: number, body: unknown) =>
  vi.fn((_url: string) => Promise.resolve({ status, json: () => Promise.resolve(body) }));

afterEach(() => {
  cleanup();
  takePreviewWish();
  vi.unstubAllGlobals();
});

describe("the preview's page", () => {
  it("shows the headline, the facts, the positions and the other games", () => {
    render(<PreviewBody preview={PREVIEW} onOpen={() => undefined} />);
    expect(screen.getByRole("heading", { name: PREVIEW.headline })).toBeTruthy();
    expect(screen.getByText(PREVIEW.sentences[1]!)).toBeTruthy();
    // The bar holds the chance, so its sentence isn't said a second time.
    expect(screen.queryByText(PREVIEW.sentences[0]!)).toBeNull();
    expect(screen.getByText("You: 66% to win")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("21.4");
    expect(screen.getByText(PREVIEW.others[0]!)).toBeTruthy();
    expect(document.body.textContent).toContain("KC at BUF");
    expect(document.body.textContent).toContain("DAL at NYG");
    expect(document.body.textContent).not.toContain("after the first kickoff");
  });

  it("shows the page's own chance for the same week, and no other week's", () => {
    const page = { week: 9, mineTeam: 1, theirTeam: 2, chance: 0.37, others: [] };
    render(<PreviewBody preview={PREVIEW} page={page} onOpen={() => undefined} />);
    expect(screen.getByText("You: 37% to win")).toBeTruthy();
    expect(document.body.textContent).not.toContain("66%");
    cleanup();
    render(<PreviewBody preview={PREVIEW} page={{ ...page, week: 8 }} onOpen={() => undefined} />);
    expect(screen.getByText("You: 66% to win")).toBeTruthy();
    expect(copiedText(PREVIEW)).toContain("66% chance");
  });

  it("keeps a finished week's words, the chance's sentence among them", () => {
    render(<PreviewBody preview={{ ...PREVIEW, state: "over" }} onOpen={() => undefined} />);
    expect(screen.getByText(PREVIEW.sentences[0]!)).toBeTruthy();
    expect(document.body.textContent).not.toContain("66% to win");
  });

  it("keeps the first three sentences open and the rest under More", () => {
    const sentences = ["Odds.", "One.", "Two.", "Three.", "Four."];
    render(<PreviewBody preview={{ ...PREVIEW, sentences }} onOpen={() => undefined} />);
    const more = document.querySelector("details")!;
    expect(more.textContent).toBe("MoreFour.");
    expect(more.open).toBe(false);
  });

  it("draws the other games as teams when the page lists the same ones", () => {
    const side = (teamId: string, name: string, odds: number) =>
      ({ teamId, name, chance: odds, left: 3 }) as TeamScoreOut;
    const others = [{ first: side("3", "Newts", 0.7), second: side("4", "Otters", 0.3) }];
    const page = { week: 9, mineTeam: 1, theirTeam: 2, chance: 0.37, others };
    render(<PreviewBody preview={PREVIEW} page={page} onOpen={() => undefined} />);
    expect(screen.getByText("70%")).toBeTruthy();
    expect(screen.queryByText(PREVIEW.others[0]!)).toBeNull();
  });

  it("names your side You and keeps a very long team name whole", () => {
    const them = "The Extraordinarily Long Named Crab Syndicate of the Northern Reaches";
    render(<PreviewBody preview={{ ...PREVIEW, them }} onOpen={() => undefined} />);
    expect(document.querySelector(".otl-pre-top")!.textContent).toContain("You21.4");
    expect(document.querySelector(".otl-pre-top")!.textContent).toContain(them);
  });

  it("picks three to watch from both lineups, and shows none without them", () => {
    const player = (playerId: string, projected: number) =>
      ({ playerId, name: playerId, projected }) as LineupPlayerOut;
    const seat = (slot: string, mine: number, theirs: number) => ({
      slot,
      mine: player(`m${slot}`, mine),
      theirs: player(`t${slot}`, theirs),
    });
    const both = {
      week: 9,
      seats: [seat("QB", 22, 18), seat("RB", 9, 19), seat("WR", 14, 8), seat("TE", 3, 4)],
    } as unknown as MatchupOut;
    expect(threeToWatch(both, "Crabs").map((w) => w.player.name)).toEqual(["mQB", "tRB", "mWR"]);
    render(<PreviewBody preview={PREVIEW} both={both} onOpen={() => undefined} />);
    expect(screen.getByRole("heading", { name: "Three to watch" })).toBeTruthy();
    cleanup();
    render(<PreviewBody preview={PREVIEW} onOpen={() => undefined} />);
    expect(screen.queryByRole("heading", { name: "Three to watch" })).toBeNull();
  });

  it("leads to the lineup while a change is open, and never copies that", () => {
    const onOpen = vi.fn();
    render(<PreviewBody preview={PREVIEW} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: /change to make/ }));
    expect(onOpen).toHaveBeenCalledWith("lineup");
    expect(copiedText(PREVIEW)).toBe(
      `Week 9: ${PREVIEW.headline}\n${PREVIEW.sentences.join("\n")}`,
    );
  });

  it("points a finished week to its recap and says when it was made late", () => {
    const onOpen = vi.fn();
    const done = { ...PREVIEW, state: "over" as const, started: true, late: true };
    render(<PreviewBody preview={done} onOpen={onOpen} />);
    expect(screen.queryByRole("button", { name: /change to make/ })).toBeNull();
    expect(document.body.textContent).toContain("Made after the first kickoff.");
    fireEvent.click(screen.getByRole("button", { name: /week recap/ }));
    expect(onOpen).toHaveBeenCalledWith("week-recap");
  });

  it("says so when there is no game", () => {
    const none = { ...PREVIEW, state: "none" as const, headline: "No game this week" };
    render(<PreviewBody preview={none} onOpen={() => undefined} />);
    expect(screen.getByText("No game this week.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("copies the text, and says when copying fails", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<PreviewBody preview={PREVIEW} onOpen={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copied.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(copiedText(PREVIEW));
    writeText.mockRejectedValueOnce(new Error("no"));
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copying didn't work. Try again.")).toBeTruthy();
    vi.stubGlobal("navigator", {});
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copying isn't allowed here.")).toBeTruthy();
  });
});

describe("asking for the preview", () => {
  it("sends the Sleeper name, never one for ESPN", async () => {
    const fetch = answer(200, PREVIEW);
    await loadPreview(fetch, "https://x.test", "t", "sleeper", "1", "me");
    await loadPreview(fetch, "https://x.test", "t", "espn", "1", "me");
    expect(fetch.mock.calls.map(([url]) => url.replace("https://x.test", ""))).toEqual([
      "/api/v1/sleeper/leagues/1/preview?user=me",
      "/api/v1/espn/leagues/1/preview",
    ]);
  });

  it("is a problem when the answer isn't a preview or the call fails", async () => {
    const odd = await loadPreview(answer(200, null), "https://x.test", "t", "espn", "1", null);
    expect(odd.kind).toBe("problem");
    const gone = await loadPreview(answer(404, {}), "https://x.test", "t", "espn", "1", null);
    expect(gone.kind).not.toBe("ok");
  });
});

describe("the address #preview", () => {
  it("opens This week with the preview", () => {
    expect(parseDeepLink("#preview")).toMatchObject({ tab: "week", preview: true });
    expect(parseDeepLink("#week")?.preview).toBeUndefined();
  });

  it("is taken once, and not after a minute", () => {
    wishPreview(1000);
    expect(takePreviewWish(2000)).toBe(true);
    expect(takePreviewWish(2000)).toBe(false);
    wishPreview(1000);
    expect(takePreviewWish(62_000)).toBe(false);
  });

  it("opens the preview from the card's link, asked for before or after", async () => {
    const props = {
      fetch: answer(200, PREVIEW),
      serverUrl: "https://x.test",
      token: "t",
      platform: "espn",
      leagueId: "1",
      storage: { getItem: () => null, setItem: () => undefined },
      now: () => 0,
    } as unknown as PreviewLinkProps;
    wishPreview();
    render(<PreviewLink {...props} />);
    expect(await screen.findByRole("heading", { name: PREVIEW.headline })).toBeTruthy();
  });
});

describe("the preview's picture", () => {
  const context = { font: "", measureText: (text: string) => ({ width: text.length * 20 }) };

  it("breaks a long sentence into lines that fit", () => {
    const lines = wrap(context as unknown as Ctx, "word ".repeat(30).trim());
    expect(lines.length).toBeGreaterThan(1);
    expect(lines.every((line) => line.length * 20 <= 952)).toBe(true);
    expect(lines.join(" ")).toBe("word ".repeat(30).trim());
  });

  it("carries the headline and the facts, and nothing about my plans", () => {
    const card = previewCard(PREVIEW);
    expect(card.alt).toContain(PREVIEW.headline);
    expect(card.alt).toContain(PREVIEW.sentences[1]);
    expect(card.alt).not.toContain("change to make");
  });
});

describe("the preview through a Sunday", () => {
  const man = (playerId: string, more: Partial<LineupPlayerOut>): LineupPlayerOut =>
    ({
      playerId,
      name: playerId,
      position: "WR",
      team: "KC",
      injury: null,
      projected: 12,
      low: 3,
      high: 24,
      kickoff: "2026-11-08T18:00:00Z",
      ...more,
    }) as LineupPlayerOut;
  const done = man("Done", { scored: 20.9, projected: 20.9, low: 20.9, high: 20.9 });
  const blank = man("Blanked", { scored: 0, projected: 0, low: 0, high: 0 });
  const on = man("Playing", { scored: 8.4, projected: 15.1 });
  const later = man("Later", { projected: 11.5 });
  const bye = { ...man("Bye", { projected: 0 }), kickoff: null } as unknown as LineupPlayerOut;
  const out = man("Out", { injury: "Out", projected: 0.1 });
  const lineups = (mine: LineupPlayerOut[], theirs: LineupPlayerOut[]) =>
    ({
      week: 9,
      current: true,
      mine: { scored: 29.3 },
      theirs: { scored: 0 },
      seats: mine.map((player, i) => ({ slot: "WR", mine: player, theirs: theirs[i] ?? null })),
    }) as unknown as MatchupOut;
  const page = {
    week: 9,
    mineTeam: 1,
    theirTeam: 2,
    chance: 0.02,
    others: [],
    started: true,
    score: { mine: 84.2, theirs: 101.6 },
  };
  const text = (): string => document.body.textContent;

  it("shows the card's totals before kickoff, not the positions added up", () => {
    const totals = { mine: 115.3, theirs: 106.5 };
    const morning = { ...page, started: false, score: null, totals };
    render(<PreviewBody preview={PREVIEW} page={morning} onOpen={() => undefined} />);
    expect(document.querySelector(".otl-pre-top")!.textContent).toContain("You115.3");
    expect(text()).toContain("106.5");
  });

  it("leads with what is left once a game has begun, and never calls a score expected", () => {
    const both = lineups([done, on, bye], [blank, later, out]);
    render(<PreviewBody preview={PREVIEW} page={page} both={both} onOpen={() => undefined} />);
    expect(document.querySelector(".otl-pre-top")!.textContent).toContain("You84.2");
    expect(text()).toContain("101.6");
    expect(text()).toContain("You: 2% to win");
    const left = [...document.querySelectorAll(".otl-pre-left .otl-pre-who")];
    expect(left.map((n) => n.textContent)).toEqual(["Playing", "Later"]);
    expect(text()).toContain("8.4 so far15.1 expected");
    expect(text()).toContain("11.5 expected");
    expect(text()).not.toContain("20.9 expected");
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText("Said before kickoff")).toBeTruthy();
    const data = leftData(PREVIEW, page, both);
    expect(copiedText(data)).toBe(
      "Week 9: Ferret Legion 84.2, Crab Syndicate 101.6\n" +
        "Ferret Legion still to play: Playing.\nCrab Syndicate still to play: Later.",
    );
  });

  it("says nobody is left on a side whose games are over", () => {
    const both = lineups([later], [blank]);
    render(<PreviewBody preview={PREVIEW} page={page} both={both} onOpen={() => undefined} />);
    expect(text()).toContain("Nobody left to play.");
    expect(leftData(PREVIEW, page, both).sentences[1]).toBe("Crab Syndicate: nobody left to play.");
  });

  it("names the link for the stage, and has none once every game is over", async () => {
    const props = {
      fetch: answer(200, PREVIEW),
      serverUrl: "https://x.test",
      token: "t",
      platform: "espn",
      leagueId: "1",
      storage: { getItem: () => null, setItem: () => undefined },
      now: () => 0,
    } as unknown as PreviewLinkProps;
    render(<PreviewLink {...props} page={{ ...page, started: false }} />);
    expect(screen.getByRole("button").textContent).toBe("Read the preview");
    cleanup();
    render(<PreviewLink {...props} page={page} />);
    expect(screen.getByRole("button").textContent).toBe("Who is still to play");
    cleanup();
    wishPreview();
    render(<PreviewLink {...props} over />);
    await Promise.resolve();
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.querySelector("dialog")).toBeNull();
    expect(takePreviewWish()).toBe(false);
  });
});
