/** Going back to a pick from the end of a practice draft, and the comparison after. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut, RecentPickOut, TeamReport } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { Finished } from "../src/practice/Finished";
import { DEFAULT_SETTINGS, type PracticeState } from "../src/practice/load";
import { PastDrafts } from "../src/practice/Past";
import {
  freshLast,
  loadLast,
  loadPast,
  PAST_KEY,
  pastOf,
  saveLast,
  type PastDraft,
  type PastPlayer,
} from "../src/practice/past-list";

afterEach(cleanup);

const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;

function memory(data: Record<string, string> = {}): TextStore {
  return {
    getItem: (key) => data[key] ?? null,
    setItem: (key, value) => {
      data[key] = value;
    },
  };
}

const pick = (round: number, name: string): RecentPickOut => ({
  pickNo: round * 10,
  round,
  team: "You",
  isYou: true,
  kept: false,
  name,
  position: "WR",
  price: null,
  playerId: name,
  nflTeam: "HOU",
});
const MINE = [pick(1, "Ann"), pick(2, "Bo"), pick(3, "Cy")];

const player = (name: string): PastPlayer => ({
  playerId: name,
  name,
  position: "WR",
  nflTeam: "HOU",
  at: "1.01",
});

function past(n: number, extra: Partial<PastDraft> = {}): PastDraft {
  return {
    draftId: id(n),
    at: 1_798_000_000_000 + n,
    kind: "k",
    label: "12 teams · PPR",
    teams: 12,
    auction: false,
    slot: 4,
    grade: "B+",
    rank: 4,
    playoffs: 0.6,
    helped: 0,
    choices: [],
    team: ["Ann", "Bo", "Cy"].map(player),
    ...extra,
  };
}

function server(status = 201, detail = "") {
  const fetch = vi.fn((_url: string, _init: { body?: string }) =>
    Promise.resolve({
      status,
      json: () => Promise.resolve(status === 201 ? { draftId: id(9) } : { detail }),
    }),
  );
  return { fetch, api: { fetch, baseUrl: "https://otc.example", token: "k" } };
}

function end(props: Partial<Parameters<typeof Finished>[0]> = {}) {
  return (
    <Finished
      api={server().api}
      draftId={id(1)}
      teams={12}
      auction={null}
      mine={MINE}
      result={past(1)}
      noReport={false}
      past={[past(1)]}
      settings={DEFAULT_SETTINGS}
      onStarted={() => undefined}
      storage={memory()}
      {...props}
    />
  );
}

const tap = (name: RegExp): void => {
  fireEvent.click(screen.getByText("Try it differently"));
  fireEvent.click(screen.getByRole("button", { name }));
};

describe("try it differently", () => {
  it("lists the picks, and a tap starts a draft from that one", async () => {
    const { fetch, api } = server();
    const storage = memory();
    const onStarted = vi.fn((draft: PracticeState) =>
      saveLast(storage, freshLast(draft.draftId, DEFAULT_SETTINGS)),
    );
    // "Finish for me" took the last two of the three: one of them is before round 3.
    render(end({ api, storage, onStarted, result: past(1, { helped: 2 }) }));
    expect(screen.getByRole("list", { name: "Your picks" }).textContent).toContain("Round 2Bo");
    tap(/Round 3 *Cy/);
    await waitFor(() => expect(onStarted).toHaveBeenCalledOnce());
    expect(fetch.mock.calls[0]?.[0]).toContain(`/api/v1/practice/${id(1)}/again`);
    expect(JSON.parse(fetch.mock.calls[0]?.[1].body ?? "{}")).toEqual({ pickNo: 30 });
    expect(loadLast(storage, id(9))).toMatchObject({
      helped: 1,
      choices: [],
      again: { draftId: id(1), round: 3, pickNo: 30 },
    });
  });

  it("says the draft is no longer kept, and the button goes", async () => {
    const { api } = server(404);
    render(end({ api }));
    tap(/Round 1 *Ann/);
    await screen.findByText("This draft is no longer kept.");
    expect(screen.queryByText("Try it differently")).toBeNull();
  });

  it("says why when the server can't, and keeps the picks to try again", async () => {
    const { api } = server(503, "Practice is full right now.");
    render(end({ api }));
    tap(/Round 1 *Ann/);
    await screen.findByText(/Practice is full right now/);
    expect(screen.getByRole("button", { name: /Round 1 *Ann/ })).toHaveProperty("disabled", false);
  });

  it("leaves out a kept player: his pick was never a turn", () => {
    render(end({ mine: [{ ...pick(1, "Ann"), kept: true }, ...MINE.slice(1)] }));
    expect(screen.queryByRole("button", { name: /Round 1/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Round/ })).toHaveLength(2);
  });

  it("isn't offered after an auction", () => {
    const auction = { budget: 200, budgetLeft: 0 } as AuctionOut;
    render(end({ auction }));
    expect(screen.queryByText("Try it differently")).toBeNull();
  });
});

describe("the draft that went back", () => {
  const again = { draftId: id(1), round: 2, pickNo: 20 };

  it("is set beside the one it came from", () => {
    const now = past(2, {
      again,
      grade: "A-",
      rank: 2,
      team: ["Ann", "Di", "Cy"].map(player),
    });
    const { container } = render(end({ result: now, past: [now, past(1)] }));
    const since = container.querySelector(".otp-since")?.textContent;
    expect(since).toContain("From round 2: grade B+ to A-, 4th to 2nd of 12.");
    expect(since).toContain("New on your team: Di.");
    expect(since).toContain("Gone from it: Bo.");
    expect(since).toContain("The other teams pick again too.");
  });

  it("says so when nothing changed, and nothing once the other is off the list", () => {
    const now = past(2, { again });
    const { container, rerender } = render(end({ result: now, past: [now, past(1)] }));
    expect(container.querySelector(".otp-since")?.textContent).toContain(
      "grade B+ both times, 4th of 12 both times.You ended with the same players.",
    );
    rerender(end({ result: now, past: [now] }));
    expect(container.querySelector(".otp-since")).toBeNull();
  });

  it("is kept with its round, and drafts from before still show", () => {
    const draft = { draftId: id(2), teams: 12, rounds: 15, auction: null, slot: 4, mine: [] };
    const report = { grade: "A", powerRank: 1, playoffs: 0.8 } as TeamReport;
    const last = { ...freshLast(id(2)), again };
    expect(pastOf(draft as unknown as PracticeState, report, last, 5).again).toEqual(again);
    const storage = memory({ [PAST_KEY]: JSON.stringify([past(2, { again }), past(1)]) });
    const kept = loadPast(storage);
    expect(kept.map((d) => d.again)).toEqual([again, undefined]);
    render(<PastDrafts past={kept} onClear={() => undefined} />);
    const rows = screen.getByRole("heading", { name: "Your practice drafts" }).parentElement;
    expect(rows?.textContent?.match(/from round 2/g)).toHaveLength(1);
  });
});
