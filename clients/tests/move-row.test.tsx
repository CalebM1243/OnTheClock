/** One injury tag on every player, and a move that reads the same on every tab
 * (issues #1385, #1388 and #1390). */
import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  LineupOut,
  LineupPlayerOut,
  TradePlayerOut,
  WaiverAdvice,
  WaiverAlert,
  WaiverMove,
  WaiverPlayer,
} from "../src/core/api.gen";
import { LineupView } from "../src/league/Lineup";
import { MoveRow, pickupMove } from "../src/league/move-row";
import { lineupJobs, pickupJobs, type Job } from "../src/league/this-week";
import { Faces } from "../src/league/TradePieces";
import { AdviceView } from "../src/league/Waivers";
import { StatusTag } from "../src/ui/StatusTag";

afterEach(cleanup);

const NOW = Date.parse("2026-12-24T12:00:00Z");
const OLD = "2026-12-01T12:00:00Z";

const lp = (name: string, extra: Partial<LineupPlayerOut> = {}): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  counted: null,
  low: 4,
  high: 18,
  kickoff: "2026-12-27T18:00:00Z",
  ...extra,
});
const wp = (name: string, extra: Partial<WaiverPlayer> = {}): WaiverPlayer => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  perGame: 9,
  projected: 9,
  counted: null,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  ...extra,
});
const DOUBT = { injury: "Questionable", projected: 7.2, counted: 4.6 };
const LINEUP = {
  week: 16,
  team: "Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.4,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 110,
  opponentPoints: 105,
  weeklySource: "sleeper",
  autoSubs: [],
  holes: [
    { slot: "TE", player: lp("Ivan Reserve", { injury: "IR" }), reason: "IR", fix: null },
    {
      slot: "RB",
      player: lp("Hurt Back", { injury: "Out" }),
      reason: "Out",
      fix: { start: lp("Fresh"), sit: null, pointsChange: 9, oddsChange: 0.02, moves: [] },
    },
  ],
  changes: [
    {
      start: lp("Sure One"),
      sit: lp("Doubt One", DOUBT),
      pointsChange: 5.4,
      oddsChange: null,
      moves: [{ player: lp("Cal"), slot: "FLEX" }],
    },
  ],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: lp("Doubt One", DOUBT) }],
  projectionsAt: "2026-12-24T11:00:00Z",
  rainPending: false,
} as unknown as LineupOut;

const MOVE: WaiverMove = {
  add: wp("New Guy", DOUBT),
  drop: wp("Old Guy", { injury: "Out" }),
  toIr: null,
  gain: 14.7,
  bid: 15,
  addable: "unknown",
  after: [],
  dropStarts: false,
  fromNextWeek: false,
  overLimit: null,
  weeksLeft: null,
  weeks: 4,
};
const alert = (player: WaiverPlayer, extra: Partial<WaiverAlert> = {}): WaiverAlert => ({
  kind: "injury",
  action: "watch",
  adds: null,
  inLineup: false,
  inSetLineup: false,
  inactivesOut: false,
  overLimit: null,
  player,
  pointsAtStake: 0,
  replacement: null,
  started: false,
  weeks: 1,
  ...extra,
});
const trend = (name: string) => ({
  player: wp(name, { updatedAt: OLD }),
  adds: 10,
  gain: 1,
  drop: null,
  toIr: null,
  worthClaim: false,
  addable: "now" as const,
  overLimit: null,
});
const ADVICE = {
  season: 2026,
  week: 16,
  played: [],
  lookAgain: null,
  guillotine: null,
  budgetLeft: null,
  projectionsAt: "2026-12-24T11:00:00Z",
  starters: [],
  roster: [
    wp("Doubt One", { ...DOUBT, statusChanged: true }),
    wp("Ivan Reserve", { injury: "IR" }),
    wp("Hurt Back", { injury: "Out" }),
  ],
  moves: [MOVE],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  trendingAt: OLD,
  newsWindow: null,
  refreshSeconds: null,
  resting: [],
  trending: [trend("Up One"), trend("Up Two")],
  alerts: [
    alert(wp("Hurt Back", { injury: "Out" }), {
      action: "replace",
      replacement: MOVE,
      pointsAtStake: 8.9,
      inSetLineup: true,
    }),
    alert(wp("Doubt One", DOUBT)),
    alert(wp("Up Three"), { kind: "rising", action: "claim", pointsAtStake: 3, adds: 5 }),
  ],
  irReturns: [{ player: wp("Back Again"), drop: wp("Old Guy"), toIr: null, noRoom: false }],
} as unknown as WaiverAdvice;

const waivers = (advice = ADVICE): HTMLElement =>
  render(<AdviceView advice={advice} now={NOW} onRefresh={() => undefined} />)
    .container as HTMLElement;
const lineup = (): HTMLElement =>
  render(<LineupView lineup={LINEUP} now={NOW} onRefresh={() => undefined} />)
    .container as HTMLElement;
const text = (node: Element | null | undefined): string =>
  (node?.textContent ?? "").replace(/\s+/g, " ").trim();

const TRADED = ["Out", "IR", "Questionable"].map((injury, i): TradePlayerOut => ({
  playerId: String(i),
  name: `Traded ${i}`,
  position: "WR",
  team: "KC",
  rosPoints: 80,
  injury,
}));

describe("a player's injury status", () => {
  it("is the one tag everywhere, and no name carries brackets", () => {
    const pages = [
      waivers(),
      lineup(),
      render(
        <>
          {[...lineupJobs(LINEUP), ...pickupJobs(ADVICE, LINEUP, NOW).pickups].map((job) => (
            <MoveRow key={job.key} move={job} />
          ))}
          <Faces players={TRADED} />
        </>,
      ).container,
    ];
    for (const page of pages) {
      const names = [...page.querySelectorAll("strong, .otl-job-title, .otl-job-detail")];
      expect(names.length).toBeGreaterThan(3);
      expect(names.map(text).filter((name) => name.includes("("))).toEqual([]);
      const tags = [...page.querySelectorAll(".op-injury")];
      expect(new Set(tags.map((tag) => text(tag).split("on ")[0]))).toEqual(
        new Set(["Out", "IR", "Questionable"]),
      );
      for (const tag of tags) {
        // Its one place: the end of the position and club, not beside the name.
        expect(tag.parentElement?.className).toBe("op-meta");
        expect(tag.previousElementSibling?.textContent).toBe("KC");
        expect(tag.getAttribute("data-quiet")).toBe(String(text(tag) === "Questionable"));
        tag.remove();
      }
      // Nothing but the tag says it.
      for (const fold of page.querySelectorAll("details")) fold.remove();
      expect(text(page)).not.toMatch(/\((Out|IR|Questionable)|Questionable/);
    }
  });

  it("keeps a status it has no words for, and says the short ones in full", () => {
    const { container } = render(
      <>
        <StatusTag status="NFI" />
        <StatusTag status="IR" />
      </>,
    );
    expect(text(container)).toBe("NFIIRon injured reserve");
  });

  it("leaves what he scores if he plays to the grey line", () => {
    const grey = [...lineup().querySelectorAll(".op-meta")].map(text);
    expect(grey).toContain("RB KC Questionable 4.6 pts, 7.2 if he plays");
    cleanup();
    const roster = [...waivers().querySelectorAll(".otl-rows .op-meta")].map(text);
    expect(roster[0]).toBe("WR KC Questionable 7.2 if he plays new since your ESPN read");
  });
});

describe("a move", () => {
  it("reads the same on This week as on its own tab", () => {
    const jobs = lineupJobs(LINEUP);
    const row = (key: string, all: readonly Job[] = jobs): string => {
      const job = all.find((one) => one.key.startsWith(key));
      return text(job && render(<MoveRow move={job} />).container);
    };
    const change = row("change-");
    const pickup = row("add-", pickupJobs(ADVICE, LINEUP, NOW).pickups);
    cleanup();
    expect(change).toMatch(/\+5\.4 pts this week Move Cal to FLEX Before Sun \d+:\d\d [AP]M$/);
    expect(pickup).toMatch(/\+14\.7 pts next 4 weeks Bid \$15 ?Check waivers/);
    const swaps = [...lineup().querySelectorAll(".otl-swap")].map(text);
    expect(swaps.some((row) => row.startsWith(change))).toBe(true);
    expect([...waivers().querySelectorAll(".otl-advice")].map(text)).toContain(pickup);
  });

  it("opens a tag's whole sentence on a tap, also in a row that opens a tab", () => {
    const why = "Check that New Guy isn't on waivers";
    const page = waivers();
    const said = (): boolean =>
      [...page.querySelectorAll(".otl-job-by")].some((line) => text(line) === why);
    const tag = page.querySelector(`button .otl-tag[title="${why}"]`) as HTMLElement;
    expect(said()).toBe(false);
    fireEvent.click(tag);
    expect(said()).toBe(true);
    fireEvent.click(tag);
    expect(said()).toBe(false);
    const [job] = pickupJobs(ADVICE, LINEUP, NOW).pickups;
    const alone = render(<MoveRow move={job!} />).container;
    fireEvent.click(alone.querySelector(`button .otl-tag[title="${why}"]`) as HTMLElement);
    expect(text(alone.querySelector(".otl-job-by"))).toBe(why);
  });
});

describe("whom a pickup stands in for", () => {
  const notes = (move: Partial<WaiverMove>): readonly string[] =>
    pickupMove({ ...MOVE, ...move }, ADVICE, NOW).notes;

  it("names the hurt player where the answer does", () => {
    // The first alert is for Hurt Back, whose pickup is New Guy.
    expect(notes({ add: wp("New Guy") })).toContain("Your WR Hurt Back is out.");
    expect(notes({ add: wp("Someone Else") }).join()).not.toContain("Your WR");
  });

  it("stays quiet where the row already shows him leaving", () => {
    const hurt = wp("Hurt Back", { injury: "Out" });
    expect(notes({ add: wp("New Guy"), drop: hurt }).join()).not.toContain("Your WR");
    expect(notes({ add: wp("New Guy"), drop: null, toIr: hurt }).join()).not.toContain("Your WR");
  });
});

describe("the lists on Waivers", () => {
  it("say once that every trending row rests on last week's numbers", () => {
    const words = "These use last week's projections.";
    const page = waivers();
    expect(text(page)).toContain(words);
    expect(text(page)).not.toContain("Old projection");
    cleanup();
    const [first, second] = ADVICE.trending;
    const mixed = { ...second!, player: { ...second!.player, updatedAt: ADVICE.projectionsAt } };
    const some = text(waivers({ ...ADVICE, trending: [first!, mixed] }));
    expect(some).not.toContain(words);
    expect(some).toContain("Old projection");
  });

  it("leads with what asks for something, and folds the rest under the moves", () => {
    const page = waivers();
    const [out, ...others] = [...page.querySelectorAll(".otl-wv-head .otl-alert-list > li")];
    expect(others).toEqual([]);
    expect(text(out)).toContain("−8.9 pts this week In your lineup and out this week.");
    expect(out?.querySelector(".ot-down")).not.toBeNull();
    const fold = page.querySelector(".otl-wv-left > details.otl-foldcard");
    expect(text(fold?.querySelector("summary"))).toBe("1 rising player, 1 injured on your bench");
    expect((fold as HTMLDetailsElement).open).toBe(false);
    const rows = [...(fold?.querySelectorAll(".otl-alert-list > li") ?? [])];
    const rising = rows.find((row) => text(row).startsWith("Up Three"));
    const doubt = rows.find((row) => row !== rising);
    expect(text(rising)).toMatch(/^Up Three WR KC Rising \+3\.0 pts/);
    expect(text(rising)).not.toContain("worth a claim");
    expect(text(doubt)).toContain("No effect on your lineup");
    expect(doubt?.querySelector(".otl-job-pts")).toBeNull();
  });

  it("leads from an alert to its move, and from a starter who is out to Lineup", () => {
    const open = vi.fn();
    const show = (inSetLineup: boolean): HTMLElement =>
      render(
        <AdviceView
          advice={{ ...ADVICE, alerts: [{ ...ADVICE.alerts[0]!, inSetLineup }] }}
          now={NOW}
          onRefresh={() => undefined}
          onOpenTab={open}
        />,
      ).container as HTMLElement;
    const starter = show(true).querySelector(".otl-alert-list .otl-textlink") as HTMLElement;
    expect(text(starter)).toBe("Fix your lineup");
    fireEvent.click(starter);
    expect(open).toHaveBeenCalledWith("lineup");
    cleanup();
    const link = show(false).querySelector(".otl-foldcard .otl-textlink") as HTMLElement;
    expect(text(link)).toBe("See the move");
    const target = document.getElementById("otl-move-New Guy") as HTMLElement;
    const scroll = vi.fn();
    target.scrollIntoView = scroll;
    fireEvent.click(link);
    expect(scroll).toHaveBeenCalledOnce();
    expect(document.activeElement).toBe(target);
  });
});

describe("why a pickup is worth it, and when its claim runs", () => {
  const row = (move: Partial<WaiverMove>, advice = ADVICE) => {
    const plain = { add: wp("New Guy"), drop: wp("Old Guy", { perGame: 4 }), addable: "claim" };
    const full = { ...MOVE, ...plain, ...move } as WaiverMove;
    const { container } = render(<MoveRow move={pickupMove(full, advice, NOW)} />);
    const text = container.textContent ?? "";
    cleanup();
    return text;
  };

  it("says what each player scores a game", () => {
    const text = row({});
    expect(text).toContain("9.0 a game");
    expect(text).toContain("4.0 a game");
    expect(row({ drop: null })).toContain("9.0 a game");
    expect(row({ drop: wp("Old Back", { position: "RB", perGame: 4 }) })).toContain("4.0 a game");
  });

  it("never sets a lower average against a higher one, and says why he is the one", () => {
    const tight = { add: wp("New Guy", { position: "TE" }) };
    const drop = wp("Old Back", { position: "RB", perGame: 12, projected: 10 });
    const said = (move: Partial<WaiverMove>, roster: readonly WaiverPlayer[] = []): string =>
      row({ ...tight, drop, ...move }, { ...ADVICE, alerts: [], roster: [...roster] });
    const kittle = (injury: string | null, perGame = 11): WaiverPlayer =>
      wp("George Kittle", { position: "TE", injury, perGame });
    expect(said({})).not.toMatch(/a game|this week|Fills|Your/);
    expect(said({ fills: "TE" })).toContain("Fills your empty TE spot");
    expect(said({ fills: "TE" })).not.toContain("a game");
    expect(said({}, [kittle("IR")])).toContain("Your TE George Kittle is on IR");
    expect(said({}, [kittle("Out")])).toContain("Your TE George Kittle is out");
    // In doubt, healthy, or no better than the player to add: he is not the reason.
    for (const no of [kittle("Questionable"), kittle(null), kittle("IR", 5)]) {
      expect(said({}, [no])).not.toContain("Kittle");
    }
    expect(said({ toIr: kittle("IR"), drop: null, fills: "TE" })).not.toContain("Fills");
  });

  it("says how many weeks the gain counts, one way", () => {
    expect(row({ weeks: 4 })).toContain("next 4 weeks");
    expect(row({ weeks: 1 })).toContain("this week");
    expect(row({ weeks: 3, weeksLeft: 3 })).toContain("next 3 weeks");
    expect(row({ weeks: undefined as never, weeksLeft: 2 })).toContain("next 2 weeks");
    expect(row({ weeks: undefined as never })).toContain("next weeks");
  });

  it("says this week's points where those set the two apart, and else nothing", () => {
    const better = row({ drop: wp("Old Guy", { perGame: 10, projected: 2 }) });
    expect(better).toContain("9.0 this week");
    expect(better).toContain("2.0 this week");
    const neither = row({ drop: wp("Old Guy", { perGame: 10, projected: 10 }) });
    expect(neither).not.toMatch(/a game|this week/);
  });

  it("keeps the words about a player in doubt", () => {
    expect(row({ add: wp("New Guy", DOUBT) })).toContain("4.6 pts, 7.2 if he plays");
  });

  it("names the claim's time only for a claim, and only when it is known", () => {
    const claimRuns = new Date(2026, 11, 30, 2).toISOString();
    expect(row({ claimRuns })).toContain("Claim New Guy: claims run ");
    expect(row({ claimRuns })).toMatch(/Runs Wed.* 2:00 AM/);
    expect(row({})).toContain("On waivers");
    expect(row({ claimRuns: "odd" })).toContain("On waivers");
    expect(row({ claimRuns, addable: "now" })).toContain("Free now");
  });
});
