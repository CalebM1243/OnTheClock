/** The short list between turns ("take the first one still there") and the line that
 * says the player first on it is gone. Neither may change who is first or the order. */
import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ChannelMessage } from "../src/core/messages";
import { reduce, type DraftState } from "../src/core/state";
import {
  FIRST_LOOK_NOTE,
  GONE_BY_THEN,
  GONE_PICKS,
  IF_GONE,
  LIKELY_GONE_UNDER,
  LIKELY_YOURS,
  PLAN_ROWS,
  buildView,
  planOf,
} from "../src/core/view";
import { demoDynasty, demoMessages, demoNews } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { spokenLine } from "../src/ui/spoken";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

type AdviceMessage = Extract<ChannelMessage, { type: "advice" }>;
type LiveMessage = Extract<ChannelMessage, { type: "live" }>;

const adviceOf = (picksMade: number): AdviceMessage =>
  structuredClone(
    demoMessages(demo({ picksMade })).find((m) => m.type === "advice"),
  ) as AdviceMessage;

/** The demo, between turns (pick 27 of 10 teams: the person is 7th), with the first
 * options' chances to be there set as given (whole percent) and no others kept. */
function between(chances: readonly number[] | null, picksMade = 26): DraftState {
  const state = demoState({ picksMade });
  if (chances === null) return state;
  const message = adviceOf(picksMade);
  const options = message.advice.advice.options;
  (message.advice.advice as any).options = options.slice(0, chances.length).map((option, i) => ({
    ...option,
    pHere: (chances[i] ?? 0) / 100,
  }));
  return reduce(state, { kind: "message", message });
}

const view = (state: DraftState) => buildView(state, 7, NOW).advice;
const names = (rows: readonly { name: string }[]) => rows.map((row) => row.name);

describe("planOf", () => {
  it("is 75 percent, and three rows", () => {
    expect(LIKELY_YOURS).toBe(75);
    expect(PLAN_ROWS).toBe(3);
  });

  it.each([
    // always the first three; the first likely one among them is the marked one
    [[95, 90, 80], [0, 1, 2], 0, false],
    [[22, 39, 90], [0, 1, 2], 2, false],
    [[40, 80, 99], [0, 1, 2], 1, false],
    [[16, 38, 98], [0, 1, 2], 2, false],
    [[75, 10], [0, 1], 0, false],
    [[74, 75], [0, 1], 1, false],
    [[19, 91], [0, 1], 1, false],
    [[95], [0], 0, false],
    // none of the three is likely: the first later one, set apart unless he is rank 4
    [[30, 40, 50, 80, 90], [0, 1, 2, 3], 3, false],
    [[30, 40, 50, 60, 80, 90], [0, 1, 2, 4], 4, true],
    [[30, 40, 50, 60, 61, 62, 63, 64, 65, 80], [0, 1, 2, 9], 9, true],
    [[30, 40, 50, 60, 70], [0, 1, 2], null, false],
    [[30, 40], [0, 1], null, false],
    [[30], [0], null, false],
    [[], [], null, false],
  ])("chances %j", (chances, rows, likely, apart) => {
    expect(planOf(chances)).toEqual({ rows, likely, apart, unlikely: [] });
  });
});

describe("planOf, with next to no chance among the first three", () => {
  it("is under 5 percent", () => {
    expect(LIKELY_GONE_UNDER).toBe(5);
  });

  it.each([
    [[0, 0, 0, 89], [3], 3, [0, 1, 2]],
    [[0, 0, 1, 84], [3], 3, [0, 1, 2]],
    [[3, 30, 80], [1, 2], 2, [0]],
    // 5 keeps its row, 4 does not
    [[4, 5, 20], [1, 2], null, [0]],
    // the likely one takes the last of the three places
    [[2, 40, 60, 20, 90], [1, 2, 4], 4, [0]],
    [[0, 0, 0, 10, 20, 30, 80], [3, 4, 6], 6, [0, 1, 2]],
    // later ones with next to no chance are passed over
    [[0, 50, 0, 2, 6, 7, 8], [1, 4, 5], null, [0, 2]],
    [[0, 1, 2, 3, 4], [], null, [0, 1, 2]],
    [[0, 30, 40, 50, 60], [1, 2, 3], null, [0]],
    [[0, 0, 0, 40, 60], [3, 4], null, [0, 1, 2]],
    [[2], [], null, [0]],
  ])("chances %j", (chances, rows, likely, unlikely) => {
    expect(planOf(chances)).toEqual({ rows, likely, apart: false, unlikely });
  });
});

describe("the short list without those likely gone", () => {
  const draw = (state: DraftState) =>
    render(<Panel onChooseSlot={() => {}} onRetry={() => {}} view={buildView(state, 7, NOW)} />);

  it("keeps true ranks, names the rest in one line, and loses nobody", () => {
    const state = between([0, 0, 1, 2, 89, 50]);
    const advice = view(state);
    const wanted = state.advice!.advice.advice.options.map((option) => option.name);
    expect(advice.plan?.rows.map((row) => row.rank)).toEqual([5, 6]);
    expect(advice.plan?.likely).toBe(0);
    expect(advice.plan?.apart).toBeNull();
    expect(advice.plan?.unlikely).toEqual(wanted.slice(0, 3));
    expect(advice.others.map((row) => row.rank)).toEqual([1, 2, 3, 4]);
    expect(names([...advice.plan!.rows, ...advice.others]).sort()).toEqual([...wanted].sort());
    expect(advice.best?.name).toBe(wanted[0]);

    draw(state);
    expect(document.querySelectorAll(".otc-plan-row")).toHaveLength(2);
    expect(screen.queryByText(IF_GONE)).toBeNull();
    expect(document.querySelector(".otc-plan-unlikely")?.textContent).toBe(
      `${GONE_BY_THEN} ${wanted.slice(0, 3).join(", ")}.`,
    );
    // Last on the card.
    expect(document.querySelector(".otc-plan")?.lastElementChild?.className).toContain(
      "otc-plan-unlikely",
    );
  });

  it("has only the line when all are under 5, with everybody in the table", () => {
    const state = between([0, 1, 2, 4]);
    const advice = view(state);
    expect(advice.plan?.rows).toEqual([]);
    expect(advice.plan?.note).toBeNull();
    expect(advice.plan?.afterLabel).toBe("All options");
    expect(advice.others.map((row) => row.rank)).toEqual([1, 2, 3, 4]);

    draw(state);
    expect(document.querySelector(".otc-plan-rows")).toBeNull();
    expect(screen.getByText(new RegExp(GONE_BY_THEN))).toBeTruthy();
    expect(screen.getByRole("table", { name: "All options" })).toBeTruthy();
  });

  it("gives one of them his row back once his chance passes it", () => {
    expect(view(between([0, 0, 0, 89])).plan?.rows.map((row) => row.rank)).toEqual([4]);
    const back = view(between([0, 6, 0, 89])).plan;
    expect(back?.rows.map((row) => row.rank)).toEqual([2, 4]);
    expect(back?.unlikely).toHaveLength(2);
  });

  it("has no line when all three have a chance, or with no odds", () => {
    draw(between([22, 39, 90]));
    expect(screen.queryByText(new RegExp(GONE_BY_THEN))).toBeNull();
    cleanup();
    const noOdds = adviceOf(26);
    (noOdds as any).noOddsBecause = "no model";
    draw(reduce(between(null), { kind: "message", message: noOdds }));
    expect(screen.queryByText(new RegExp(GONE_BY_THEN))).toBeNull();
  });

  it("still says the one first on the list is gone, and reads the advice's new first", () => {
    const state = takeFirst(between(null, 26), 27);
    const message = structuredClone(state.advice!) as AdviceMessage;
    (message.advice.advice as any).options = message.advice.advice.options.map((option, i) => ({
      ...option,
      pHere: i < 3 ? 0 : 0.9,
    }));
    const after = buildView({ ...state, advice: message }, 7, NOW);
    expect(after.advice.gone).toContain("He was first on your list.");
    expect(spokenLine(after)).toContain(`Best pick now: ${after.advice.listed[0]!.name}`);
    expect(after.advice.plan?.unlikely[0]).toBe(after.advice.listed[0]!.name);
  });
});

describe("the short list in the advice", () => {
  it("opens with the first rows and marks the likely one", () => {
    const advice = view(between([22, 39, 90, 95, 99]));
    expect(advice.plan?.heading).toBe("First look");
    expect(advice.plan?.rows.map((row) => row.rank)).toEqual([1, 2, 3]);
    expect(advice.plan?.likely).toBe(2);
    expect(advice.plan?.afterLabel).toBe("After them");
    expect(advice.others.map((row) => row.rank)).toEqual([4, 5]);
  });

  it("keeps all three rows when the first is likely, marks the first likely one", () => {
    const advice = view(between([95, 90, 30, 20]));
    expect(advice.plan?.heading).toBe("First look");
    expect(advice.plan?.rows.map((row) => row.rank)).toEqual([1, 2, 3]);
    expect(advice.plan?.likely).toBe(0);
    expect(advice.plan?.afterLabel).toBe("After them");
    expect(advice.others.map((row) => row.rank)).toEqual([4]);
  });

  it("is 'After him' after one row, when there is only one option", () => {
    const advice = view(between([95]));
    expect(advice.plan?.afterLabel).toBe("After him");
    expect(advice.others).toEqual([]);
  });

  it("sets a later likely one apart unless he is rank 4", () => {
    expect(view(between([30, 40, 50, 80])).plan?.apart).toBeNull();
    const far = view(between([30, 40, 50, 60, 80, 90])).plan;
    expect(far?.rows.map((row) => row.rank)).toEqual([1, 2, 3, 5]);
    expect(far?.apart).toBe(3);
    expect(view(between([95, 90, 80, 70])).plan?.apart).toBeNull();
  });

  it("says the whole-draft check comes on your turn, only where it runs", () => {
    expect(view(between([22, 39, 90])).plan?.note).toBe(FIRST_LOOK_NOTE);
    const state = between([22, 39, 90]);
    for (const change of [
      { bestBall: true },
      { leagueKind: "keeper" as const },
      { keepers: [{} as never] },
      { settings: { ...state.live!.snapshot.context.settings, draftType: "linear" as const } },
    ]) {
      const other = structuredClone(state);
      Object.assign(other.live!.snapshot.context, change);
      expect(buildView(other, 7, NOW).advice.plan?.note).toBeNull();
    }
    const mock = structuredClone(state);
    Object.assign(mock.live!.snapshot.context, { leagueKind: "mock" });
    expect(buildView(mock, 7, NOW).advice.plan?.note).toBe(FIRST_LOOK_NOTE);
  });

  it("adds the first later likely one with his true rank when none of three is", () => {
    const advice = view(between([30, 40, 50, 60, 80, 90]));
    expect(advice.plan?.rows.map((row) => row.rank)).toEqual([1, 2, 3, 5]);
    expect(advice.plan?.likely).toBe(3);
    expect(advice.others.map((row) => row.rank)).toEqual([4, 6]);
  });

  it("marks nobody when none reaches it, and works with one option", () => {
    expect(view(between([30, 40, 50, 60])).plan?.likely).toBeNull();
    const one = view(between([40]));
    expect(one.plan?.rows).toHaveLength(1);
    expect(one.others).toEqual([]);
  });

  it("holds each option once and all of them, in the advice's order", () => {
    for (const chances of [
      [22, 39, 90, 50],
      [16, 38, 98],
      [19, 91, 5],
      [30, 40, 50, 60, 80, 90],
    ]) {
      const state = between(chances);
      const advice = view(state);
      const listed = [...(advice.plan?.rows ?? []), ...advice.others];
      const wanted = state.advice!.advice.advice.options.map((option) => option.name);
      expect(new Set(names(listed)).size).toBe(listed.length);
      expect(names(listed).sort()).toEqual([...wanted].sort());
      // By true rank they are the advice's order; the plan's rows come first.
      const byRank = [...listed].sort((a, b) => a.rank - b.rank);
      expect(names(byRank)).toEqual(wanted);
      // The best pick and the order are as before.
      expect(advice.best?.name).toBe(wanted[0]);
      expect(names(listed.slice(0, 3))).toEqual(wanted.slice(0, 3));
    }
  });

  it("keeps today's card with no odds, on the clock, on your turn, or in a dynasty draft", () => {
    const noOdds = adviceOf(26);
    (noOdds as any).noOddsBecause = "no model";
    expect(view(reduce(between(null), { kind: "message", message: noOdds })).plan).toBeNull();
    expect(view(demoState({ picksMade: 30 })).plan).toBeNull();
    expect(view(between(null)).plan).not.toBeNull();
    const dynasty = reduce(between(null), {
      kind: "message",
      message: demoDynasty(adviceOf(26), "startup"),
    });
    expect(view(dynasty).plan).toBeNull();
  });
});

describe("the Panel", () => {
  it("draws the rows, the mark, the heading and the table after them", () => {
    render(
      <Panel
        onChooseSlot={() => {}}
        onRetry={() => {}}
        view={buildView(between([22, 39, 90, 50]), 7, NOW)}
      />,
    );
    const rows = [...document.querySelectorAll(".otc-plan-row")];
    expect(rows).toHaveLength(3);
    expect(within(rows[2] as HTMLElement).getByText("Likely still there")).toBeTruthy();
    expect(screen.getByText("First look")).toBeTruthy();
    expect(screen.getByText(FIRST_LOOK_NOTE)).toBeTruthy();
    expect(screen.queryByText(IF_GONE)).toBeNull();
    expect(screen.getByRole("table", { name: "After them" })).toBeTruthy();
  });

  it("says 'If those three are gone' above a later likely player, not above rank 4", () => {
    const draw = (chances: number[]) =>
      render(
        <Panel
          onChooseSlot={() => {}}
          onRetry={() => {}}
          view={buildView(between(chances), 7, NOW)}
        />,
      );
    draw([30, 40, 50, 60, 80]);
    const rows = [...document.querySelectorAll(".otc-plan-row")] as HTMLElement[];
    expect(rows).toHaveLength(4);
    expect(within(rows[3]!).getByText(IF_GONE)).toBeTruthy();
    cleanup();
    draw([30, 40, 50, 80]);
    expect(screen.queryByText(IF_GONE)).toBeNull();
  });

  it("says who is gone", () => {
    render(
      <Panel onChooseSlot={() => {}} onRetry={() => {}} view={buildView(goneState(), 7, NOW)} />,
    );
    expect(screen.getByText(/is gone/).textContent).toMatch(
      /is gone \(.+, 3\.03\)\. He was first on your list\./,
    );
  });
});

/** The list is for pick 27 (3.07); then pick 27's neighbour takes the first player. */
function goneState(takenBy: "other" | "me" = "other", picksMade = 27): DraftState {
  const before = between(null, picksMade - 1);
  return takeFirst(before, picksMade, takenBy);
}

function takeFirst(
  before: DraftState,
  picksMade: number,
  takenBy: "other" | "me" = "other",
  at = picksMade - 1,
  by?: string,
): DraftState {
  const best = before.advice!.advice.advice.options.find(
    (option) =>
      !before.live!.snapshot.picks.some((pick) => pick.player.playerKey.endsWith(option.playerId)),
  )!;
  const live = structuredClone(
    demoMessages(demo({ picksMade })).find((m) => m.type === "live"),
  ) as LiveMessage;
  const mine = before.advice!.advice.managerId;
  (live.snapshot as any).picks = live.snapshot.picks.map((pick, i) =>
    i === at
      ? {
          ...pick,
          manager:
            takenBy === "me" || by !== undefined
              ? { ...pick.manager, platformId: takenBy === "me" ? mine : by }
              : pick.manager,
          player: {
            ...pick.player,
            platformId: best.playerId,
            playerKey: `sleeper:${best.playerId}`,
            name: best.name,
          },
        }
      : pick,
  );
  return reduce(before, { kind: "message", message: live });
}

describe("'is gone'", () => {
  const gone = (state: DraftState) => view(state).gone;
  const first = (state: DraftState) => state.advice!.advice.advice.options[0]!.name;

  it("names the player, the team and the pick when another team takes him", () => {
    const before = between(null, 26);
    const state = takeFirst(before, 27);
    expect(gone(state)).toBe(
      `${first(before)} is gone (${gone(state)!.match(/\((.+), 3\.0\d\)/)![1]}, 3.03). He was first on your list.`,
    );
  });

  it("says nothing when you took him, or nothing was taken", () => {
    expect(gone(takeFirst(between(null, 26), 27, "me"))).toBeNull();
    expect(gone(between(null, 26))).toBeNull();
  });

  const liveAt = (made: number): LiveMessage =>
    demoMessages(demo({ picksMade: made })).find((m) => m.type === "live") as LiveMessage;

  it("is said for three picks, the one that took him and the two after", () => {
    const before = between(null, 24);
    expect(GONE_PICKS).toBe(3);
    // Pick 25 took him.
    expect(gone(takeFirst(before, 25, "other", 24))).not.toBeNull();
    expect(gone(takeFirst(before, 27, "other", 24))).not.toBeNull();
    expect(gone(takeFirst(before, 28, "other", 24))).toBeNull();
  });

  it("goes when the pick is undone", () => {
    const state = takeFirst(between(null, 26), 27);
    expect(gone(state)).not.toBeNull();
    expect(gone(reduce(state, { kind: "message", message: liveAt(26) }))).toBeNull();
  });

  it("is not said on the person's own turn", () => {
    const state = takeFirst(between(null, 26), 27);
    expect(gone(reduce(state, { kind: "message", message: liveAt(30) }))).toBeNull();
  });

  it("is replaced when it happens again", () => {
    const first = takeFirst(between(null, 26), 27);
    const again = takeFirst(first, 28);
    expect(again.gone?.pickNo).toBe(28);
    expect(again.gone?.name).not.toBe(first.gone?.name);
  });

  it("keeps the latest when two picks land at once", () => {
    const before = between(null, 26);
    const options = before.advice!.advice.advice.options;
    const live = structuredClone(
      demoMessages(demo({ picksMade: 28 })).find((m) => m.type === "live"),
    ) as LiveMessage;
    (live.snapshot as any).picks = live.snapshot.picks.map((pick, i) =>
      i === 26 || i === 27
        ? {
            ...pick,
            player: {
              ...pick.player,
              platformId: options[i - 26]!.playerId,
              playerKey: `sleeper:${options[i - 26]!.playerId}`,
              name: options[i - 26]!.name,
            },
          }
        : pick,
    );
    const state = reduce(before, { kind: "message", message: live });
    expect(state.gone?.name).toBe(options[1]!.name);
    expect(state.gone?.pickNo).toBe(28);
  });

  it("is not said after a reconnect with the whole board, or after a team change", () => {
    const before = between(null, 26);
    const reconnected = reduce(
      { ...before, live: null },
      {
        kind: "message",
        message: demoMessages(demo({ picksMade: 40 })).find(
          (m) => m.type === "live",
        ) as LiveMessage,
      },
    );
    expect(reconnected.gone).toBeNull();
    const state = takeFirst(before, 27);
    expect(reduce(state, { kind: "otherTeam" }).gone).toBeNull();
    expect(buildView(state, 3, NOW).advice.gone).toBeNull();
  });

  it("goes once the person has picked after him, even with the next advice a pick away", () => {
    // He went at pick 30; the person's own pick is 31 (their list was for that pick).
    const before = between(null, 29);
    const after = takeFirst(before, 31, "other", 29);
    expect(after.gone?.pickNo).toBe(30);
    expect(after.live!.snapshot.picks.at(-1)!.manager.platformId).toBe(
      before.advice!.advice.managerId,
    );
    expect(gone(after)).toBeNull();
  });

  it("is not set on the clock, where no list is waiting", () => {
    const clock = demoState({ picksMade: 30 });
    expect(clock.advice!.advice.onTheClock).toBe(true);
    const state = takeFirst(clock, 31, "other", 30, "someone-else");
    expect(state.gone).toBeNull();
  });

  it("is the last of two picks that land at once, whatever order they arrive in", () => {
    const before = between(null, 26);
    const options = before.advice!.advice.advice.options;
    const live = structuredClone(
      demoMessages(demo({ picksMade: 28 })).find((m) => m.type === "live"),
    ) as LiveMessage;
    const picks = live.snapshot.picks.map((pick, i) =>
      i === 26 || i === 27
        ? {
            ...pick,
            player: {
              ...pick.player,
              platformId: options[i - 26]!.playerId,
              playerKey: `sleeper:${options[i - 26]!.playerId}`,
              name: options[i - 26]!.name,
            },
          }
        : pick,
    );
    [picks[26], picks[27]] = [picks[27]!, picks[26]!];
    (live.snapshot as any).picks = picks;
    const state = reduce(before, { kind: "message", message: live });
    expect(state.gone?.pickNo).toBe(28);
    expect(state.gone?.name).toBe(options[1]!.name);
  });

  it("is not said for another team's list, or when the pick holds someone else now", () => {
    const state = takeFirst(between(null, 26), 27);
    expect(gone(state)).not.toBeNull();
    expect(gone({ ...state, gone: { ...state.gone!, managerId: "not-me" } })).toBeNull();
    expect(gone({ ...state, gone: { ...state.gone!, playerId: "nobody" } })).toBeNull();
    // Undone, then someone else takes that number: the board is the demo's own.
    const redone = reduce(state, {
      kind: "message",
      message: liveAt(27),
    });
    expect(gone(redone)).toBeNull();
  });

  it("is said in a keeper draft, where keepers sit on the board at much later picks", () => {
    const state = takeFirst(between(null, 26), 27);
    const live = structuredClone(state.live!);
    const mine = state.advice!.advice.managerId;
    const keeper = (pickNo: number, platformId: string, id: string) => ({
      ...live.snapshot.picks[0]!,
      pickNo,
      isKeeper: true,
      manager: { ...live.snapshot.picks[0]!.manager, platformId },
      player: { ...live.snapshot.picks[0]!.player, platformId: id, playerKey: `espn:${id}` },
    });
    (live.snapshot as any).picks = [
      ...live.snapshot.picks,
      keeper(150, mine, "k1"),
      keeper(151, "someone-else", "k2"),
    ];
    const kept = reduce(state, { kind: "message", message: live });
    expect(gone(kept)).toBe(gone(state));
    expect(gone(kept)).not.toBeNull();
  });

  it("names the team that took him", () => {
    const state = takeFirst(between(null, 26), 27);
    const pick = state.live!.snapshot.picks.find((one) => one.pickNo === 27)!;
    const team = state.live!.snapshot.context.managers.find(
      (manager) => manager.platformId === pick.manager.platformId,
    )!;
    expect(gone(state)).toContain(`(${team.teamName}, `);
  });
});

describe("when the list is not shown", () => {
  it("rounds the chance to the percent, so 74.6 counts as 75", () => {
    expect(view(between([22, 39, 74.6])).plan?.likely).toBe(2);
    expect(view(between([22, 39, 74.4])).plan?.likely).toBeNull();
  });

  it("has no list when one row has no chance", () => {
    const state = between([22, 39, 90]);
    const message = structuredClone(state.advice!) as any;
    message.advice.advice.options[1].pHere = null;
    expect(view({ ...state, advice: message }).plan).toBeNull();
  });

  it("has no list on your turn with advice from a pick ago", () => {
    const state = between(null, 29);
    expect(view(state).plan).not.toBeNull();
    const turn = reduce(state, {
      kind: "message",
      message: demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "live") as LiveMessage,
    });
    expect(turn.advice!.advice.onTheClock).toBe(false);
    expect(view(turn).plan).toBeNull();
  });

  it("has no list when the advice is for the clock, even once the pick is made", () => {
    const state = demoState({ picksMade: 30 });
    const made = reduce(state, {
      kind: "message",
      message: demoMessages(demo({ picksMade: 31 })).find((m) => m.type === "live") as LiveMessage,
    });
    expect(made.advice!.advice.onTheClock).toBe(true);
    expect(view(made).plan).toBeNull();
  });

  it("has no list when the person has no pick left", () => {
    const state = between(null);
    const message = structuredClone(state.advice!) as any;
    message.advice.pickNo = null;
    expect(view({ ...state, advice: message }).plan).toBeNull();
  });
});

describe("the rows of the list", () => {
  const show = (state: DraftState) =>
    render(<Panel onChooseSlot={() => {}} onRetry={() => {}} view={buildView(state, 7, NOW)} />);

  it("carry the injury tag, the news badge and the research, and the notes follow the table", () => {
    const state = between([22, 39, 90, 50]);
    const options = state.advice!.advice.advice.options;
    const advice = {
      ...state.advice!,
      injuries: { [options[0]!.playerId]: "IR" },
    };
    const withNews = reduce(
      { ...state, advice },
      { kind: "message", message: demoNews(adviceOf(26)) },
    );
    show(withNews);
    const rows = [...document.querySelectorAll(".otc-plan-row")] as HTMLElement[];
    expect(rows).toHaveLength(3);
    expect(within(rows[0]!).getByRole("button", { name: ", on injured reserve" })).toBeTruthy();
    expect(within(rows[0]!).getByText("News: Injury")).toBeTruthy();
    expect(within(rows[2]!).getByText("News: Depth chart")).toBeTruthy();
    expect(within(rows[0]!).getByText(/^Research/)).toBeTruthy();
    const note = screen.getByText(/Adjusted by research on/);
    const table = screen.getByRole("table", { name: "After them" });
    expect(table.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
