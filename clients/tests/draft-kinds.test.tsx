/** Keeper and dynasty leagues before the draft (#3197): the keeper job, no practice for a
 * dynasty league, and no card that only repeats the list. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { SinceLooked } from "../src/board/SinceLooked";
import { joinEspnLists } from "../src/league/espn-listed";
import { readState } from "../src/league/draft-state";
import { leagueSays, readyFor } from "../src/site/GetReady";
import { keepersDone, kindOfSource, rememberFormat, rememberRead, rememberWorkedOut } from "../src/site/league-kind"; // prettier-ignore
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { loadReady, rememberFacts } from "../src/site/ready";
import { canPractice } from "../src/site/can-practice";

afterEach(cleanup);

const NOW = Date.UTC(2027, 7, 20);
const DAY = 86_400_000;
const setup: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "sleeper", id: "55" },
  settingsRead: true,
  scoringChecked: true,
  slot: 3,
};

function store() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  };
}

function list(kept: ReturnType<typeof store>, over: Partial<LeagueSetup> = {}) {
  rememberFacts(kept, "sleeper:55", { dateMs: NOW + 5 * DAY, readAt: NOW, drafted: false });
  const used = { ...setup, ...over };
  const ready = readyFor({
    setup: used,
    ready: loadReady(kept),
    now: NOW,
    ...leagueSays(kept, used.source),
  });
  return ready?.items ?? [];
}

const keeperRow = (items: ReturnType<typeof list>) =>
  items.find((item) => /keep|kept/i.test(item.text));

describe("the keeper job", () => {
  it("is the first open job after the league's settings, in an auction too", () => {
    for (const auction of [false, true]) {
      const kept = store();
      rememberRead(kept, "55", { leagueKind: "keeper" });
      const items = list(kept, { auction });
      const row = keeperRow(items);
      expect(row).toMatchObject({ mark: "todo", task: "Choose your keepers" });
      expect(row?.link?.href).toBe("/app/keepers/#fill");
      expect(items.find((item) => item.mark === "todo")).toBe(row);
    }
  });

  it("is done once worked out here, until the next season", () => {
    const kept = store();
    rememberRead(kept, "55", { leagueKind: "keeper" });
    rememberWorkedOut(kept, "55", NOW - DAY);
    expect(keeperRow(list(kept))).toMatchObject({
      mark: "done",
      text: "Keepers worked out yesterday",
    });
    rememberWorkedOut(kept, "55", NOW - 200 * DAY);
    expect(keeperRow(list(kept))?.mark).toBe("todo");
  });

  it("says how many the league's own answer lists, and forgets them when unset again", () => {
    const kept = store();
    rememberRead(kept, "55", { leagueKind: "keeper", kept: 12 });
    expect(keeperRow(list(kept))?.text).toBe("12 players are kept in your league");
    rememberRead(kept, "55", { leagueKind: "keeper" });
    expect(keepersDone(kept, "55").kept).toBeUndefined();
    expect(keeperRow(list(kept))?.mark).toBe("todo");
  });

  it("is not asked where the league keeps nobody, or nothing is known", () => {
    expect(keeperRow(list(store()))).toBeUndefined();
    const kept = store();
    rememberRead(kept, "55", { leagueKind: "redraft" });
    expect(keeperRow(list(kept))).toBeUndefined();
  });
});

describe("a dynasty league", () => {
  const practice = (items: ReturnType<typeof list>) =>
    items.some((item) => /practice/i.test(item.text));

  it("has no practice row, on a first visit by its name in the list of leagues", () => {
    const kept = store();
    expect(practice(list(kept))).toBe(true);
    rememberFormat(kept, "55", "best ball dynasty");
    expect(practice(list(kept))).toBe(false);
    expect(canPractice({ teams: 12, kind: kindOfSource(kept, setup.source) })).toBe(false);
  });
});

describe("what the leagues' answers say", () => {
  it("counts Sleeper's kept players", () => {
    const read = readState({ status: "pre_draft", leagueKind: "keeper", kept: ["1", "2"] });
    expect(read).toMatchObject({ leagueKind: "keeper", kept: 2 });
  });

  it("knows an ESPN keeper league from the practice list alone", () => {
    const [league] = joinEspnLists(
      [],
      [{ leagueId: "7", season: 2027, drafted: false, keeperLeague: true, kept: [{ playerId: "9" }] }], // prettier-ignore
      NOW,
    );
    expect(league).toMatchObject({ leagueKind: "keeper", kept: ["9"] });
  });
});

describe("Since you last looked on the Draft page", () => {
  const shown = (players: unknown[]) =>
    render(
      <SinceLooked
        serverUrl="https://otc.example"
        token="t"
        onlyNews
        fetch={() =>
          Promise.resolve({
            status: 200,
            json: () =>
              Promise.resolve({ since: "2027-08-01", off: false, hasList: true, players }),
          })
        }
      />,
    );

  it("stays away until a player on the list has news", async () => {
    shown([]);
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole("heading")).toBeNull();
    cleanup();
    shown([{ playerId: "1", name: "Ann Back", position: "RB", team: "DEN", day: "2027-08-02", movedClub: { before: "NYJ", after: "DEN" }, injury: null, place: null }]); // prettier-ignore
    await waitFor(() => expect(screen.getByRole("heading").textContent).toBe("Since you last looked")); // prettier-ignore
  });
});
