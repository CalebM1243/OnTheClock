/** "Your running backs": who has each backup, and that nobody without a league sees it. */
import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Handcuffs, HandcuffTeam, TradeLeagueOut } from "../src/core/api.gen";
import { REMEMBERED_KEY } from "../src/dashboard/remembered";
import { HandcuffsApp } from "../src/handcuffs/HandcuffsApp";
import { startsAhead, UNKNOWN_BACKUP, yourBacks } from "../src/handcuffs/yours";
import { ESPN_AGE, TITLE } from "../src/handcuffs/YoursCard";

afterEach(cleanup);

/** A club whose backs have ESPN numbers 100·n+1 and +2 and Sleeper ids s…1 and s…2. */
function club(n: number, code: string): HandcuffTeam {
  return {
    team: code,
    name: `Club ${code}`,
    logo: code.toLowerCase(),
    starter: `${code} Starter`,
    backup: `${code} Backup`,
    starterId: `espn:${n * 100 + 1}`,
    backupId: `espn:${n * 100 + 2}`,
    starterSleeperId: `s${n}1`,
    backupSleeperId: `s${n}2`,
  };
}
const TEAMS = [club(1, "SEA"), club(2, "DET"), club(3, "MIA"), club(4, "KC")];
const LIST: Handcuffs = { line: "Depth charts as of today.", teams: TEAMS };

const player = (playerId: string, name: string, position = "RB") => ({
  playerId,
  name,
  position,
  team: null,
  injury: null,
  rosPoints: 0,
});

function league(mine: ReturnType<typeof player>[], theirs: ReturnType<typeof player>[] = []) {
  return {
    deadlineAt: null,
    deadlineWeek: null,
    keepsPlayers: false,
    maxPlayers: 16,
    projectionsAt: null,
    week: 5,
    weeklySource: "",
    weeksCounted: 4,
    teams: [
      { teamId: "1", label: "Me", mine: true, players: mine },
      { teamId: "2", label: "The Others", mine: false, players: theirs },
    ].map((t) => ({ record: "0-0", reserve: [], tendency: null, ...t })),
  } satisfies TradeLeagueOut;
}

const sleeper = (n: number, spot: 1 | 2, code: string) =>
  player(`s${n}${spot}`, `${code} ${spot === 1 ? "Starter" : "Backup"}`);

describe("who has whom", () => {
  it("lists free backups first, then taken and your own", () => {
    const rows = yourBacks(
      league(
        [sleeper(1, 1, "SEA"), sleeper(2, 1, "DET"), sleeper(3, 1, "MIA"), sleeper(1, 2, "SEA")],
        [sleeper(2, 2, "DET")],
      ),
      "sleeper",
      TEAMS,
    );
    expect(rows.map((r) => [r.back, r.who])).toEqual([
      ["MIA Starter", "Free"],
      // Both of one club are yours: one row, and his backup is "Yours".
      ["SEA Starter", "Yours"],
      ["DET Starter", "The Others"],
    ]);
  });

  it("says who starts ahead of a backup, and admits a back it doesn't know", () => {
    const rows = yourBacks(
      league([sleeper(1, 2, "SEA"), player("zz", "Nobody Atall"), player("q", "A Kicker", "K")]),
      "sleeper",
      TEAMS,
    );
    expect(rows.map((r) => r.note)).toEqual([startsAhead("SEA Starter"), UNKNOWN_BACKUP]);
  });

  it("says nothing of a backup it can't match by id, never that he is free", () => {
    const unmatched = [{ ...club(1, "SEA"), backupSleeperId: null }];
    const [row] = yourBacks(league([sleeper(1, 1, "SEA")]), "sleeper", unmatched);
    expect(row).toMatchObject({ backup: "SEA Backup", who: null });
  });

  it("matches by id before a name two men share", () => {
    const shared = [
      { ...club(1, "SEA"), starter: "Sam Same" },
      { ...club(2, "DET"), starter: "Sam Same" },
    ];
    const [row] = yourBacks(league([player("s21", "Sam Same")]), "sleeper", shared);
    expect(row?.backup).toBe("DET Backup");
  });

  it("finds an ESPN league's players by ESPN's number", () => {
    const rows = yourBacks(
      league([player("101", "Another Spelling")], [player("102", "Also Another")]),
      "espn",
      TEAMS,
    );
    expect(rows).toMatchObject([
      {
        back: "Another Spelling",
        backup: "SEA Backup",
        who: "The Others",
        note: null,
        man: { playerId: "101" },
        other: { playerId: "102", team: "SEA" },
      },
    ]);
  });
});

const store = (entries: Record<string, unknown>) => ({
  getItem: (key: string) => {
    if (!(key in entries)) return null;
    const kept = entries[key];
    return typeof kept === "string" ? kept : JSON.stringify(kept);
  },
  setItem: () => undefined,
});
const SIGNED_IN = {
  [REMEMBERED_KEY]: { token: "k".repeat(24), draftId: null, slots: {} },
};
const SLEEPER = {
  ...SIGNED_IN,
  "ontheclock.league.v1": { leagueId: "123456789", username: "someone", name: "Made Up" },
  "ontheclock.league.platform.v1": "sleeper",
};

function app(entries: Record<string, unknown>, trade: () => Response) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    return Promise.resolve(
      url.includes("trade-league") ? trade() : new Response(JSON.stringify(LIST)),
    );
  };
  const view = render(
    <HandcuffsApp drawn={LIST} serverUrl="" fetch={fetch} storage={store(entries)} />,
  );
  return { ...view, asked };
}
const answer =
  (body: unknown, status = 200) =>
  () =>
    new Response(JSON.stringify(body), { status });
const card = () => screen.findByRole("region", { name: TITLE });

describe("the card", () => {
  it("shows your backs for a Sleeper league, and each backup's word in the list", async () => {
    const { asked, container } = app(SLEEPER, answer(league([sleeper(1, 1, "SEA")])));
    const yours = within(await card());
    expect(yours.getByRole("link", { name: "See him on Waivers" }).getAttribute("href")).toBe(
      "/app/league/#player/SEA%20Backup",
    );
    expect(yours.queryByText(ESPN_AGE)).toBeNull();
    expect(container.querySelectorAll(".oth-row .oth-who-has")[0]?.textContent).toContain("Free");
    expect(asked[0]).toContain("/trade-league?user=someone");
  });

  const opens = (yours: ReturnType<typeof within>, name: string) =>
    yours.getByRole("button", { name }).getAttribute("data-player");

  it("opens the back and the backup by the Sleeper league's ids", async () => {
    app(SLEEPER, answer(league([sleeper(1, 1, "SEA")])));
    const yours = within(await card());
    expect(opens(yours, "SEA Starter, player details")).toBe("s11");
    expect(opens(yours, "SEA Backup")).toBe("s12");
    expect(yours.getByRole("link", { name: "See him on Waivers" })).toBeTruthy();
  });

  it("opens them by ESPN's numbers, and the starter a backup is behind", async () => {
    const espn = {
      ...SIGNED_IN,
      "ontheclock.league.espn.v1": "4242",
      "ontheclock.league.platform.v1": "espn",
    };
    app(espn, answer(league([player("101", "SEA Starter"), player("202", "DET Backup")])));
    const yours = within(await card());
    expect(opens(yours, "SEA Backup")).toBe("102");
    expect(opens(yours, "DET Starter")).toBe("201");
  });

  it("leaves a backup the list has no id for as plain text", () => {
    const unmatched = [{ ...club(1, "SEA"), backupSleeperId: null }];
    const [row] = yourBacks(league([sleeper(1, 1, "SEA")]), "sleeper", unmatched);
    expect(row?.other?.playerId).toBe("");
  });

  it("says how old an ESPN league is", async () => {
    app(
      {
        ...SIGNED_IN,
        "ontheclock.league.espn.v1": "4242",
        "ontheclock.league.platform.v1": "espn",
      },
      answer(league([player("101", "SEA Starter")])),
    );
    expect(within(await card()).getByText(ESPN_AGE)).toBeTruthy();
  });

  it("asks nothing and shows nothing without an account or without a league", async () => {
    for (const entries of [{}, SIGNED_IN]) {
      const { asked, container, unmount } = app(entries, answer(league([])));
      await new Promise((done) => setTimeout(done, 0));
      expect(asked).toEqual([]);
      expect(container.textContent).not.toContain(TITLE);
      expect(container.querySelector(".oth-who-has")).toBeNull();
      unmount();
    }
  });

  it("says a failed read, and shows no card before the draft or after the season", async () => {
    const failed = app(SLEEPER, answer({ detail: "no" }, 500));
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
    failed.unmount();
    const before = app(SLEEPER, answer(league([])));
    await waitFor(() => expect(before.asked).toHaveLength(2));
    await waitFor(() => expect(before.container.textContent).not.toContain("Reading your league"));
    expect(before.container.textContent).not.toContain(TITLE);
  });
});
