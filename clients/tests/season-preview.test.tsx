/** The Season preview (issue #2714): a made-up league after its draft. */
import { render } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PreviewTeamOut, SeasonPreviewOut } from "../src/core/api.gen";
import { nowPages } from "../src/league/more-layout";
import { loadPreview } from "../src/league/season-preview-load";
import { closestGame, finishText, inOrder, percent } from "../src/league/season-preview-words";
import { seasonPreviewTab } from "../src/league/SeasonPreview";
import type { TapPlayer } from "../src/player/Tap";
import { seasonPreviewCard } from "../src/share/season-preview-card";

vi.mock("../src/player/PlayerSheet", () => ({
  PlayerSheet: ({ player, ...place }: { player: TapPlayer; chosen?: boolean }) => (
    <dialog open>
      {`${player.playerId} ${String(place.chosen === true || player.bySleeperId)}`}
    </dialog>
  ),
}));

const team = (n: number, over: Partial<PreviewTeamOut> = {}): PreviewTeamOut => ({
  team: n,
  name: `Club ${n}`,
  playoffs: n / 10,
  bye: null,
  title: 0.1,
  finishBest: 1,
  finishWorst: 4,
  wins: 7,
  points: 1500 + n,
  strongest: "RB1",
  weakest: "WR2",
  lineup: [
    {
      label: "RB1",
      playerId: "sleeper:42",
      playerName: "Al Runner",
      position: "RB",
      club: "KC",
      points: 200,
      leagueRank: 1,
    },
  ],
  opponent: null,
  winsNow: 0,
  lossesNow: 0,
  tiesNow: 0,
  ...over,
});

const PREVIEW: SeasonPreviewOut = {
  season: "2027",
  frozen: false,
  madeAt: "2027-09-01T00:00:00Z",
  regularWeeks: 14,
  playoffTeams: 2,
  leagueSettings: true,
  myTeam: 1,
  teams: [
    team(1, { opponent: 2 }),
    team(2, { opponent: 1 }),
    team(3, { opponent: 4, points: 1600 }),
    team(4, { opponent: 3, points: 1400 }),
  ],
};

const answering = (status: number, body: unknown) =>
  vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status })));

describe("the words of the preview", () => {
  it("never calls a chance certain before a game is played", () => {
    expect([0, 0.001, 0.5, 0.999, 1].map(percent)).toEqual([
      "0%",
      "under 1%",
      "50%",
      "over 99%",
      "100%",
    ]);
  });

  it("says a usual finish and lists the likeliest first", () => {
    expect(finishText(team(1))).toBe("1st to 4th");
    expect(finishText(team(1, { finishBest: 12, finishWorst: 12 }))).toBe("12th");
    expect(inOrder(PREVIEW).map((t) => t.team)).toEqual([4, 3, 2, 1]);
  });

  it("finds week 1's closest game, when the platform says who plays whom", () => {
    expect(closestGame(PREVIEW.teams)?.map((t) => t.team)).toEqual([1, 2]);
    expect(closestGame([team(1), team(2)])).toBeNull();
  });
});

describe("reading the preview", () => {
  const load = (fetch: ReturnType<typeof answering>) =>
    loadPreview(fetch, "http://server", "k", "sleeper", "123", "me");

  it("asks for the person's team on Sleeper", async () => {
    const fetch = answering(200, PREVIEW);
    expect((await load(fetch)).kind).toBe("ok");
    expect(String(fetch.mock.calls[0])).toContain("/season-preview?user=me");
  });

  it("says why a league has none", async () => {
    const got = await load(answering(409, { detail: "Not drafted." }));
    expect(got).toEqual({ kind: "none", message: "Not drafted." });
  });

  it("does not take an odd answer for a preview", async () => {
    expect((await load(answering(200, { teams: 3 }))).kind).toBe("problem");
    expect((await load(answering(500, {}))).kind).toBe("problem");
  });
});

describe("the page", () => {
  const box = document.createElement("div");
  afterEach(() => {
    render(null, box);
    box.remove();
  });

  async function show(preview: SeasonPreviewOut): Promise<void> {
    document.body.append(box);
    const props = {
      serverUrl: "http://server",
      fetch: answering(200, preview),
      token: "k",
      platform: "espn" as const,
      storage: {
        getItem: (key: string) => (key.includes("espn") && key.includes("league") ? "555" : null),
        setItem: () => undefined,
        removeItem: () => undefined,
      },
    };
    render(seasonPreviewTab.panel(props as never), box);
    await vi.waitFor(() => expect(box.textContent).toContain("Club 1"));
  }

  it.each([
    ["espn:3139477", "3139477 false"],
    ["sleeper:KC", "KC true"],
  ])("opens %s by the site that number is from", async (playerId, opened) => {
    const seat = { ...team(1).lineup[0]!, playerId };
    await show({ ...PREVIEW, teams: [team(1, { lineup: [seat] })] });
    box.querySelector<HTMLButtonElement>(".otsp-detail button")!.click();
    await vi.waitFor(() => expect(box.querySelector("dialog")?.textContent).toBe(opened));
  });

  it("opens your own team, with its players, and another on a press", async () => {
    await show(PREVIEW);
    expect(box.querySelector("h2")?.textContent).toBe("How your season looks");
    expect(box.textContent).toContain("Week 1 is against Club 2.");
    expect(box.textContent).toContain("Al Runner");
    expect(box.querySelectorAll(".otsp-detail")).toHaveLength(1);
    const first = box.querySelector<HTMLButtonElement>(".otsp-row")!;
    first.click();
    await vi.waitFor(() => expect(box.textContent).toContain("Week 1 is against Club 3."));
  });

  it("writes a flex spot in short, never by its code", async () => {
    const seat = { ...team(1).lineup[0]!, label: "REC_FLEX2" };
    await show({ ...PREVIEW, teams: [team(1, { lineup: [seat], weakest: "SUPER_FLEX" })] });
    expect(box.querySelector(".otsp-slot [aria-hidden]")?.textContent).toBe("W/T");
    expect(box.querySelector(".otsp-slot .ot-sr")?.textContent).toBe("WR/TE FLEX");
    expect(box.textContent).toContain("weakest at SUPER FLEX.");
    expect(box.textContent).not.toContain("_");
  });

  it("after week 1 shows what was said beside where teams stand", async () => {
    await show({ ...PREVIEW, frozen: true, teams: [team(1, { winsNow: 2, lossesNow: 1 })] });
    expect(box.querySelector("h2")?.textContent).toBe("What we said before the season");
    expect(box.textContent).toContain("now 2-1");
    expect(box.textContent).not.toContain("closest game");
  });
});

describe("the picture and the list", () => {
  it("reads out every team in order", () => {
    expect(seasonPreviewCard(PREVIEW).alt).toContain("Club 4 40%, Club 3 30%");
  });

  it("stands first from August until kickoff, and not otherwise", () => {
    expect(nowPages(Date.UTC(2027, 7, 20))[0]).toBe("season-preview");
    expect(nowPages(Date.UTC(2027, 5, 20))).not.toContain("season-preview");
    expect(nowPages(Date.UTC(2027, 10, 20))).not.toContain("season-preview");
  });
});
