/** The end of a practice draft: its sentence, the chart of the last ones, the list on the first
 * screen, and the next draft a tap away. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut } from "../src/core/api.gen";
import { Finished } from "../src/practice/Finished";
import { DEFAULT_SETTINGS, type Client } from "../src/practice/load";
import { Agreed, GradeTile, PastChart, PastDrafts } from "../src/practice/Past";
import type { Choice, PastDraft } from "../src/practice/past-list";

afterEach(cleanup);

/** An auction's money, all spent. */
const MONEY: AuctionOut = {
  budget: 200,
  budgetLeft: 0,
  maxBid: 0,
  spotsLeft: 0,
  phase: null,
  block: null,
  lastSale: null,
};

const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;
const choice = (pickNo: number, same: boolean): Choice => ({
  pickNo,
  at: `1.0${pickNo}`,
  you: `Mine ${pickNo}`,
  top: `Theirs ${pickNo}`,
  same,
});
function past(n: number, extra: Partial<PastDraft> = {}): PastDraft {
  return {
    draftId: id(n),
    at: new Date(2026, 11, n, 12).getTime(),
    kind: "k",
    label: "12 teams · PPR",
    teams: 12,
    auction: false,
    slot: n,
    grade: "B+",
    rank: 3,
    playoffs: 0.6,
    helped: 0,
    choices: [],
    team: [
      { playerId: "9509", name: "Bijan Robinson", position: "RB", nflTeam: "ATL", at: "1.02" },
      { playerId: null, name: "Someone", position: null, nflTeam: null, at: "2.11" },
    ],
    ...extra,
  };
}

const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const press = (name: string) => fireEvent.click(button(name));

describe("a finished draft in the list on the first screen", () => {
  const rows = (list: readonly PastDraft[]) => {
    render(<PastDrafts past={list} onClear={() => undefined} />);
    // Not the row of habits above the list (#2066).
    const groups = screen.getAllByRole("group", { hidden: true });
    return groups.filter((g) => !g.classList.contains("otp-habits"));
  };
  const summary = (list: readonly PastDraft[]) =>
    rows(list).map((row) => row.querySelector("summary")?.textContent);

  it("says the grade, the spot, the league, the day and the odds", () => {
    expect(summary([past(5)])).toEqual(["Grade B+Spot 512 teams · PPR · Dec 560%playoffs"]);
    cleanup();
    expect(summary([past(5, { auction: true, playoffs: null })])).toEqual([
      "Grade B+Auction12 teams · PPR · Dec 5",
    ]);
  });

  it("has the team, and a line for help or a draft made alone only when there was any", () => {
    const [plain, both] = rows([past(5), past(4, { helped: 1, choices: [choice(1, true)] })]);
    const notes = (row: HTMLElement | undefined) =>
      [...(row?.querySelectorAll(".otp-note") ?? [])].map((p) => p.textContent);
    expect(notes(plain)).toEqual([]);
    expect(notes(both)).toEqual([
      "1 player was picked for you.",
      "On your own, you and the advice agreed on 1 of 1 pick.",
    ]);
    const team = [...plain!.querySelectorAll(".otp-past-team li")];
    expect(team.map((li) => li.querySelector(".otp-no")?.textContent)).toEqual(["1.02", "2.11"]);
    expect(team.map((li) => li.querySelector(".otp-past-name")?.textContent?.trim())).toEqual([
      "Bijan Robinson RB",
      "Someone ?",
    ]);
  });

  it("offers the rest only when there is more than five, and can keep them after all", () => {
    const onClear = vi.fn();
    const five = [5, 4, 3, 2, 1].map((n) => past(n));
    const { rerender } = render(<PastDrafts past={five} onClear={onClear} />);
    expect(screen.queryByRole("button", { name: /^Show all/ })).toBeNull();
    rerender(<PastDrafts past={[past(6), ...five]} onClear={onClear} />);
    press("Show all 6");
    expect(screen.queryByRole("button", { name: /^Show all/ })).toBeNull();
    press("Clear the list");
    expect(screen.getByText("Clear all 6? They are kept only in this browser.")).toBeTruthy();
    press("Keep them");
    expect(button("Clear the list")).toBeTruthy();
    expect(onClear).not.toHaveBeenCalled();
  });
});

describe("the chart of the last few", () => {
  const chart = () => screen.queryByRole("list", { name: /^Playoff odds of your last drafts/ });
  const columns = () =>
    within(chart()!)
      .getAllByRole("listitem")
      .map((li) => {
        const bar = li.querySelector<HTMLElement>(".otp-chart-bar");
        return [li.textContent, Number(bar?.style.getPropertyValue("--share")).toFixed(2)];
      });

  it("goes from the oldest to this one, each beside its odds and its spot", () => {
    const list = [
      past(9, { playoffs: 0.8 }),
      past(8, { playoffs: 0.4 }),
      past(7, { playoffs: 0.6 }),
    ];
    const others = [past(6, { kind: "other" }), past(5, { playoffs: null })];
    render(<PastChart draft={list[0]!} past={[...list, ...others]} />);
    expect(columns()).toEqual([
      ["60%Spot 7", "0.50"],
      ["40%Spot 8", "0.00"],
      ["80%Spot 9", "1.00"],
    ]);
    const now = within(chart()!)
      .getAllByRole("listitem")
      .map((li) => li.dataset.now);
    expect(now).toEqual([undefined, undefined, ""]);
  });

  it("doesn't make a small difference look big, and names grades in an auction", () => {
    const list = [
      past(2, { auction: true, playoffs: 0.52, grade: "A" }),
      past(1, { auction: true, playoffs: 0.5, grade: "C" }),
    ];
    render(<PastChart draft={list[0]!} past={list} />);
    expect(columns()).toEqual([
      ["50%C", "0.00"],
      ["52%A", "0.20"],
    ]);
  });

  it("shows the newest five", () => {
    const list = [7, 6, 5, 4, 3, 2, 1].map((n) => past(n));
    render(<PastChart draft={list[0]!} past={list} />);
    expect(columns().map(([words]) => words)).toEqual([3, 4, 5, 6, 7].map((n) => `60%Spot ${n}`));
  });
});

describe("a grade's tile", () => {
  it("has the grade's tone, and is big only when asked", () => {
    const { container } = render(
      <>
        <GradeTile grade="A-" />
        <GradeTile grade="F" big />
      </>,
    );
    const tiles = [...container.querySelectorAll<HTMLElement>(".otp-grade")];
    expect(tiles.map((t) => [t.textContent, t.dataset.tone, t.className])).toEqual([
      ["Grade A-", "a", "otp-grade"],
      ["Grade F", "d", "otp-grade otp-grade-big"],
    ]);
  });
});

describe("how often the person agreed with the advice", () => {
  it("is one plain line when they always did", () => {
    const { container } = render(<Agreed choices={[choice(1, true), choice(2, true)]} />);
    expect(container.querySelector("details")).toBeNull();
    expect(container.textContent).toBe("On your own, you and the advice agreed on 2 of 2 picks.");
  });
});

describe("the end of a draft", () => {
  type Reply = { status: number; body?: unknown };
  /** `reply` answers each request; `held` holds every one until it is called. */
  function client(reply: (method: string) => Reply | Promise<Reply>) {
    const sent: { method: string; body: unknown }[] = [];
    const api: Client = {
      baseUrl: "https://otc.example",
      token: "k",
      fetch: async (_url, init) => {
        const method = init.method ?? "GET";
        sent.push({ method, body: init.body === undefined ? null : JSON.parse(init.body) });
        const got = await reply(method);
        return { status: got.status, json: () => Promise.resolve(got.body ?? {}) };
      },
    };
    return { api, sent };
  }
  const finished = (props: Partial<Parameters<typeof Finished>[0]> = {}) => (
    <Finished
      api={client(() => ({ status: 201 })).api}
      draftId="practice-1"
      teams={12}
      auction={null}
      mine={[]}
      result={null}
      noReport={false}
      past={[]}
      settings={{ ...DEFAULT_SETTINGS, slot: 4 }}
      onStarted={() => undefined}
      storage={{ getItem: () => null, setItem: () => undefined }}
      {...props}
    />
  );

  it("has only words until the report is in, then the grade, the help, the chart", () => {
    const now = past(9, { helped: 3, choices: [choice(1, false)], playoffs: 0.7 });
    const { container, rerender } = render(finished());
    expect(container.querySelector(".otp-grade")).toBeNull();
    expect(container.querySelector(".otp-note")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Your grade is on its way.");
    rerender(finished({ result: now, past: [now, past(8)] }));
    expect(container.querySelector(".otp-grade-big")?.textContent).toBe("Grade B+");
    expect(screen.getByRole("status").textContent).toMatch(
      /^3rd of 12 70% playoff odds, your best/,
    );
    expect(screen.getByText("3 players were picked for you.")).toBeTruthy();
    expect(screen.getByText(/you and the advice agreed on 0 of 1 pick\./)).toBeTruthy();
    expect(screen.getByRole("list", { name: /^Playoff odds/ })).toBeTruthy();
    rerender(finished({ result: past(9) }));
    expect(screen.queryByText(/picked for you/)).toBeNull();
  });

  it("keeps the grade's place from the start, and settles only a grade that was waited for", () => {
    const now = past(9);
    const came = () => screen.getByRole("status").closest<HTMLElement>("[data-came]")?.dataset.came;
    const { container, rerender, unmount } = render(finished());
    expect(container.querySelector(".otp-grade-wait")).toBeTruthy();
    expect(came()).toBe("false");
    rerender(finished({ result: now }));
    expect(container.querySelector(".otp-grade-wait")).toBeNull();
    expect(came()).toBe("true");
    unmount();
    const again = render(finished({ result: now }));
    expect(came()).toBe("false");
    again.rerender(finished({ noReport: true }));
    expect(again.container.querySelector(".otp-grade-wait, .otp-grade")).toBeNull();
  });

  const pick = (pickNo: number, name: string, position: string, price: number | null = null) => ({
    isYou: true,
    kept: false,
    name,
    nflTeam: "JAX",
    pickNo,
    playerId: String(pickNo),
    position,
    price,
    round: Math.ceil(pickNo / 12),
    team: "You",
  });
  const row = (name: string) =>
    within(screen.getByRole("list", { name }))
      .getAllByRole("listitem")
      .map((li) => [li.querySelector("b")?.textContent, li.lastElementChild?.textContent]);

  it("shows the team as a row of faces, in the order picked, a defense by its nickname", () => {
    const { rerender } = render(finished());
    expect(screen.queryByRole("list", { name: /^Your team/ })).toBeNull();
    const mine = [pick(5, "Bijan Robinson", "RB"), pick(20, "Jacksonville Jaguars", "DEF")];
    rerender(finished({ mine }));
    expect(row("Your team, in the order picked")).toEqual([
      ["B. Robinson", "RB 1.05"],
      ["Jaguars", "DEF 2.08"],
    ]);
  });

  it("shows an auction's team with the dearest first", () => {
    const mine = [pick(1, "Cheap Man", "WR", 3), pick(2, "Dear Man", "RB", 60)];
    render(finished({ auction: MONEY, mine }));
    expect(row("Your team, most paid first")).toEqual([
      ["D. Man", "RB $60"],
      ["C. Man", "WR $3"],
    ]);
  });

  it("offers every spot of the draft, with the grade from those already tried", () => {
    const now = past(4, { grade: "C" });
    render(finished({ result: now, past: [now], teams: 3 }));
    const spot = screen.getByLabelText<HTMLSelectElement>("Draft spot");
    expect([...spot.options].map((o) => o.textContent)).toEqual([
      "Spot 1",
      "Spot 2",
      "Spot 3",
      "Random spot",
    ]);
  });

  it("starts one draft however often it is pressed, and says a refusal once", async () => {
    let answer: (reply: Reply) => void = () => undefined;
    const { api, sent } = client(() => new Promise<Reply>((give) => (answer = give)));
    const onStarted = vi.fn();
    const { container } = render(finished({ api, onStarted }));
    const form = container.querySelector("form")!;
    const submit = new Event("submit", { bubbles: true, cancelable: true });
    void act(() => void form.dispatchEvent(submit));
    expect(submit.defaultPrevented).toBe(true);
    const busy = await screen.findByRole<HTMLButtonElement>("button", {
      name: "The other teams are drafting…",
    });
    expect(busy.disabled).toBe(true);
    fireEvent.submit(form);
    expect(sent).toHaveLength(1);
    void act(() => answer({ status: 429, body: { detail: "Too many." } }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "We couldn't start your practice draftToo many.",
    );
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
    press("Draft again");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    void act(() => answer({ status: 201, body: { draftId: id(3) } }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledOnce());
    expect(onStarted).toHaveBeenCalledWith({ draftId: id(3) }, { ...DEFAULT_SETTINGS, slot: 4 });
  });

  it("offers to end by-hand drafts in the way, and leaves them when told to", async () => {
    let ended = false;
    const { api, sent } = client((method) => {
      if (method === "DELETE") ended = true;
      return ended
        ? { status: 201, body: { ended: 1 } }
        : { status: 409, body: { detail: "Full." } };
    });
    const onStarted = vi.fn();
    render(finished({ api, onStarted }));
    press("Draft again");
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    press("Keep them");
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
    press("Draft again");
    fireEvent.click(await screen.findByRole("button", { name: "Yes, end them and start" }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledOnce());
  });

  it("sends an auction's settings as they were", async () => {
    const { api, sent } = client(() => ({ status: 201 }));
    const settings = { ...DEFAULT_SETTINGS, draftType: "auction" as const, slot: 5, budget: 300 };
    render(finished({ api, auction: MONEY, settings }));
    press("Draft again");
    await waitFor(() => expect(sent.map((s) => s.body).filter(Boolean)).toEqual([settings]));
  });

  it("says where an auction's money went, most first, and what was left over", () => {
    const own = (n: number, position: string | null, price: number | null) => ({
      pickNo: n,
      playerId: `p${n}`,
      name: `Player ${n}`,
      position,
      nflTeam: "KC",
      round: n,
      team: "Mine",
      isYou: true,
      kept: false,
      price,
    });
    const mine = [own(1, "RB", 40), own(2, "WR", 60), own(3, "RB", 30), own(4, null, 1)];
    const auction = { ...MONEY, budgetLeft: 69 };
    const { rerender } = render(finished({ auction, mine }));
    const spent = screen.getByRole("region", { name: "You spent $131 of $200" });
    const lines = () => [...spent.querySelectorAll("li")].map((li) => li.textContent);
    expect(lines()).toEqual(["RB $70", "WR $60", "? $1", "Not spent $69"]);
    // A kept player has no price, and with all the money gone nothing is said to be left.
    rerender(finished({ auction: MONEY, mine: [...mine, own(5, "TE", null)] }));
    expect(lines()).toEqual(["RB $70", "WR $60", "? $1"]);
    rerender(finished());
    expect(screen.queryByText(/^You spent/)).toBeNull();
  });
});
