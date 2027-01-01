/** An ESPN league between two reads of ESPN: the scores are our own running count, the page
 * reads them every half minute, and it says whose count they are. */
import { ourCount } from "../src/league/matchup-words";
import { render } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { POLL_MS } from "../src/league/keep-current";
import { counted, LIVE_MS, livePaceMs, liveWords } from "../src/league/live-pace";
import { MatchupCard, ScoresNote } from "../src/league/MatchupCard";

type Live = NonNullable<LineupOut["live"]>;

const READ = "2026-12-27T17:22:00Z";
const NOW = Date.parse("2026-12-27T21:10:00Z");

function lineup(more: Partial<Live> = {}, live = true): LineupOut {
  const state: Live = {
    points: 88.4,
    opponentPoints: 74.9,
    left: 4,
    opponentLeft: 5,
    rough: true,
    unscored: false,
    ended: false,
    known: true,
    asOf: null,
    ...more,
  };
  return {
    week: 16,
    team: "Mine",
    opponent: "Theirs",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: true,
    oddsSet: 0.63,
    oddsBest: 0.63,
    oddsIfTheyFix: null,
    pointsSet: 131.2,
    pointsBest: 131.2,
    opponentPoints: 128.6,
    holes: [],
    changes: [],
    upside: null,
    closeCalls: [],
    best: [],
    projectionsAt: READ,
    rainPending: false,
    ...(live ? { live: state } : {}),
  } as unknown as LineupOut;
}

const OURS = lineup({ countedSince: READ });
const ESPNS = lineup();

describe("how often an ESPN lineup is read again", () => {
  it("every half minute while the scores are our count and games are on", () => {
    expect(counted(OURS)).toBe(true);
    expect(livePaceMs(OURS, "espn", NOW)).toBe(LIVE_MS);
  });

  it("at the usual pace while they are ESPN's own, which stand still", () => {
    expect(counted(ESPNS)).toBe(false);
    expect(counted(null)).toBe(false);
    expect(livePaceMs(ESPNS, "espn", NOW)).toBeNull();
  });

  it("at the usual pace once every game that counts is over", () => {
    const done = lineup({ countedSince: READ, left: 0, opponentLeft: 0, rough: false });
    expect(livePaceMs(done, "espn", NOW)).toBeNull();
  });

  it("just after a kickoff, where the count begins, and never for Yahoo", () => {
    const kickoff = new Date(NOW + 60_000).toISOString();
    const waiting = {
      ...lineup({}, false),
      best: [{ slot: "RB", player: { kickoff } }],
    } as unknown as LineupOut;
    const wait = livePaceMs(waiting, "espn", NOW);
    expect(wait).toBeGreaterThan(60_000);
    expect(wait).toBeLessThan(POLL_MS);
    expect(livePaceMs(waiting, "yahoo", NOW)).toBeNull();
    expect(livePaceMs({ ...OURS, best: waiting.best }, "yahoo", NOW)).toBeNull();
  });

  it("is said in About these numbers", () => {
    expect(liveWords("espn", true)).toContain("every half minute");
    expect(liveWords("espn", false)).toContain("refresh");
  });
});

describe("whose count the scores are", () => {
  it("says when ESPN was read and that ESPN's numbers replace ours", () => {
    const ours = ourCount(OURS);
    expect(ours?.words).toBe("Our count");
    expect(ours?.said).toMatch(/^Scores since ESPN was read \(Sun \d{1,2}:22 [AP]M\) are our own/);
    expect(ours?.said).toContain("ESPN's numbers replace them");
  });

  it("says nothing for ESPN's own scores, or before any score", () => {
    expect(ourCount(ESPNS)).toBeNull();
    expect(ourCount(lineup({}, false))).toBeNull();
    expect(ourCount(lineup({ countedSince: READ, known: false }))).toBeNull();
  });
});

describe("on the page", () => {
  const host = document.createElement("div");
  afterEach(() => render(null, host));

  it("tags the score card, with the whole sentence for a screen reader", () => {
    render(<MatchupCard lineup={OURS} changes={0} />, host);
    const tag = host.querySelector("[data-our-count]");
    expect(tag?.querySelector("[aria-hidden]")?.textContent).toBe("Our count");
    expect(tag?.querySelector(".ot-sr")?.textContent).toContain("our own count");
    // Once every game is over the numbers are still ours until ESPN is read.
    const done = lineup({ countedSince: READ, left: 0, opponentLeft: 0, rough: false });
    render(<MatchupCard lineup={done} changes={0} />, host);
    expect(host.querySelector("[data-our-count]")).not.toBeNull();
  });

  it("leaves ESPN's own scores untagged", () => {
    render(<MatchupCard lineup={ESPNS} changes={0} />, host);
    expect(host.querySelector("[data-our-count]")).toBeNull();
  });

  it("puts the sentence at the top of About these numbers", () => {
    render(<ScoresNote lineup={OURS} />, host);
    expect(host.querySelector("[data-scores-note]")?.textContent).toContain(
      "A stat correction can make the two differ",
    );
    render(<ScoresNote lineup={ESPNS} />, host);
    expect(host.querySelector("[data-scores-note]")).toBeNull();
    render(<ScoresNote lineup={null} />, host);
    expect(host.textContent).toBe("");
  });
});
