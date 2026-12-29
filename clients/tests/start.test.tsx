/** "Who should I start?" (issue #2137): the question in the address, the answer in words,
 * and the page that asks for it. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { FoundPlayer } from "../src/core/api.gen";
import { forgetAccountProbe, googleStartHref } from "../src/site/account-probe";
import { listed } from "../src/site/jump-list";
import { askStart, EMPTY, parseAddress, toAddress } from "../src/start/load";
import type { StartOut, StartPlayer } from "../src/start/load";
import { StartApp } from "../src/start/StartApp";
import { gameLine, verdict } from "../src/start/words";
import type { KeepersFetch } from "../src/keepers/load";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
beforeEach(forgetAccountProbe);

const SERVER = "https://otc.example";

function store(token = "k".repeat(24)) {
  const map = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token, draftId: null, slots: {} })],
  ]);
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
  };
}

const NAMES: Record<string, string> = { a: "Ann Back", b: "Bo Wide", c: "Cy Arm", d: "Di End" };

function row(id: string, points: number, more: Partial<StartPlayer> = {}): StartPlayer {
  return {
    playerId: id,
    name: NAMES[id] ?? null,
    position: "RB",
    team: "KC",
    opponent: "BUF",
    home: true,
    kickoff: "2026-11-08T18:00:00Z",
    injury: null,
    projected: points,
    counted: null,
    rain: null,
    why: null,
    ...more,
  };
}

const found = (id: string, team = "KC"): FoundPlayer => ({
  playerId: id,
  name: NAMES[id] ?? id,
  position: "RB",
  team,
});

interface Server {
  readonly fetch: KeepersFetch;
  readonly asked: string[];
}

const POINTS: Record<string, number> = { a: 14.2, b: 12.4, c: 12, d: 9 };

function server(answer: (ids: string[]) => Partial<StartOut> = () => ({}), status = 200): Server {
  const asked: string[] = [];
  return {
    asked,
    fetch: (url) => {
      asked.push(url.replace(SERVER, ""));
      const query = new URL(url).searchParams;
      let body: unknown = { detail: "Sleeper is unavailable" };
      if (url.includes("/keepers/players")) body = [found("a"), found("b"), found("c", "SF")];
      else if (status === 200) {
        const ids = (query.get("players") ?? "").split(",");
        const players = ids.map((id) => row(id, POINTS[id] ?? 1));
        players.sort((x, y) => (y.projected ?? 0) - (x.projected ?? 0));
        body = {
          week: 9,
          message: null,
          players,
          asOf: null,
          rainPending: false,
          ...answer(ids),
        };
      }
      return Promise.resolve({ status, json: () => Promise.resolve(body) });
    },
  };
}

function open(search: string, from: Server = server(), onAddress = vi.fn()) {
  render(
    <StartApp
      serverUrl={SERVER}
      storage={store()}
      fetch={from.fetch}
      search={search}
      onAddress={onAddress}
    />,
  );
  return { from, onAddress };
}

describe("the address", () => {
  it("says the choice, and leaves out what is usual", () => {
    const choice = { players: ["1", "KC"], scoring: "half", passTd: "6", te: "0.5" } as const;
    expect(toAddress(choice)).toBe("?players=1.KC&scoring=half&passTd=6&te=0.5");
    expect(parseAddress(toAddress(choice))).toEqual(choice);
    expect(toAddress(EMPTY)).toBe("");
  });

  it.each([
    ["", []],
    ["?players=", []],
    ["?players=1.1.2", ["1", "2"]],
    ["?players=1.2.3.4.5", ["1", "2", "3", "4"]],
    ["?players=<b>.x/y.abcdefghijk.7&scoring=lots&passTd=9&te=3", ["7"]],
  ])("takes only what is a choice from %j", (search, players) => {
    expect(parseAddress(search)).toEqual({ ...EMPTY, players });
  });

  it("is kept through a sign-in", () => {
    const path = "/app/start/?players=4034.6794&scoring=std&passTd=6&te=1";
    expect(googleStartHref(path)).toContain(encodeURIComponent("?players=4034.6794&scoring=std"));
    expect(googleStartHref("/app/start/?players=1&next=//evil")).toBe(
      "/auth/google/start?next=%2Fapp%2F",
    );
  });
});

describe("the verdict", () => {
  it("names the best and how much more than the next", () => {
    expect(verdict([row("a", 14.2), row("b", 12.4), row("c", 3)])).toEqual({
      headline: "Start Ann Back.",
      detail: "14.2 expected, 1.8 more than Bo Wide.",
    });
  });

  it("says when it is too close, comparing the numbers as counted", () => {
    const said = verdict([row("a", 14), row("b", 15, { counted: 13.6 })]);
    expect(said.headline).toBe("Too close to call: 0.4 points.");
    expect(said.detail).toBe("Ann Back is at 14.0, Bo Wide at 13.6.");
    expect(verdict([row("a", 13), row("b", 12)]).headline).toBe("Start Ann Back.");
  });

  it("leaves out who cannot be started", () => {
    const bye = row("b", 0, { why: "bye", projected: null });
    expect(verdict([row("a", 9), bye]).detail).toBe(
      "9.0 expected. Nobody else here can be started.",
    );
    expect(verdict([bye]).headline).toBe("Nobody here can be started this week.");
  });

  it("says the game where the schedule does", () => {
    const at = () => "Sun 1:00 PM";
    expect(gameLine(row("a", 1, { home: false }), at)).toBe("at BUF, Sun 1:00 PM");
    expect(gameLine(row("a", 1, { opponent: null, kickoff: null }), at)).toBe("");
  });
});

describe("asking", () => {
  it.each([
    [401, "needs-key"],
    [503, "problem"],
  ])("reads a %i", async (status, kind) => {
    const got = await askStart(server(undefined, status).fetch, SERVER, "t", {
      ...EMPTY,
      players: ["a", "b"],
    });
    expect(got.kind).toBe(kind);
  });

  it("does not take an answer of another shape", async () => {
    const odd: KeepersFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ players: "no" }) });
    const got = await askStart(odd, SERVER, "", { ...EMPTY, players: ["a"] });
    expect(got.kind).toBe("problem");
  });
});

describe("the page", () => {
  it("answers the question in its address", async () => {
    const { from } = open("?players=b.a&scoring=half");
    await screen.findByRole("heading", { name: "Start Ann Back." });
    screen.getByText("14.2 expected, 1.8 more than Bo Wide.");
    expect(from.asked).toEqual(["/api/v1/start?players=b%2Ca&scoring=half&passTd=4&te=0"]);
    const names = [...document.querySelectorAll(".ot-start-list .op-name")];
    expect(names.map((n) => n.textContent)).toEqual(["Ann Back", "Bo Wide"]);
  });

  it("adds players by name, up to four, and takes one away", async () => {
    const { onAddress } = open("");
    for (const [n, name] of [
      [1, "Ann Back"],
      [2, "Bo Wide"],
    ] as const) {
      fireEvent.input(screen.getByLabelText(`Player ${n} (type a name)`), {
        target: { value: "an" },
      });
      fireEvent.click(await screen.findByRole("button", { name: new RegExp(name) }));
    }
    await screen.findByRole("heading", { name: "Start Ann Back." });
    expect(onAddress).toHaveBeenLastCalledWith("?players=a.b");
    fireEvent.click(screen.getByRole("button", { name: "Remove Ann Back" }));
    expect(onAddress).toHaveBeenLastCalledWith("?players=b");
    await screen.findByText("Add one more to compare.");
    expect(screen.queryByRole("heading", { name: /Start/ })).toBeNull();
  });

  it("offers no fifth box, and nobody already chosen", async () => {
    open("?players=a.b.c.d");
    await screen.findByText("Four is the most. Remove one to add another.");
    expect(screen.queryByRole("searchbox")).toBeNull();
    cleanup();
    open("?players=a");
    fireEvent.input(screen.getByLabelText("Player 2 (type a name)"), {
      target: { value: "an" },
    });
    await screen.findByRole("button", { name: /Bo Wide/ });
    expect(screen.queryByRole("button", { name: /^(?!Remove).*Ann Back/ })).toBeNull();
  });

  it("asks again when the scoring changes", async () => {
    const { from, onAddress } = open("?players=a.b");
    await screen.findByRole("heading", { name: "Start Ann Back." });
    fireEvent.change(screen.getByLabelText("A catch"), { target: { value: "std" } });
    expect(onAddress).toHaveBeenLastCalledWith("?players=a.b&scoring=std");
    await waitFor(() => expect(from.asked.at(-1)).toContain("scoring=std"));
    fireEvent.change(screen.getByLabelText("Passing touchdown"), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText("Tight end catch, extra"), { target: { value: "1" } });
    expect(onAddress).toHaveBeenLastCalledWith("?players=a.b&scoring=std&passTd=6&te=1");
  });

  it("says why a player cannot be started", async () => {
    const out = server(() => ({
      players: [
        row("a", 9, { counted: 7.5, rain: "Chicago", injury: "Questionable" }),
        row("b", 0, { why: "out", injury: "IR", projected: 0 }),
      ],
    }));
    open("?players=a.b", out);
    await screen.findByText("Ruled out");
    screen.getByText(/Rain forecast in Chicago · Projected 9.0, counted for less/);
    screen.getByText("7.5 expected. Nobody else here can be started.");
  });

  it("says when it opens outside the season", async () => {
    const closed = server(() => ({ week: null, message: "Opens in week 1.", players: [] }));
    open("?players=a.b", closed);
    await screen.findByText("Opens in week 1.");
  });

  it("asks once more for a forecast still being read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const slow = server(() => ({ rainPending: true }));
    open("?players=a.b", slow);
    await screen.findByRole("heading", { name: "Start Ann Back." });
    await vi.advanceTimersByTimeAsync(20_000);
    expect(slow.asked).toHaveLength(2);
  });

  it("shows a failure with a way to try again", async () => {
    const down = server(undefined, 503);
    open("?players=a.b", down);
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    await waitFor(() => expect(down.asked).toHaveLength(2));
  });

  it("asks for a key where the server wants one", async () => {
    open("?players=a.b", server(undefined, 401));
    await screen.findByRole("heading", { name: "Sign in to compare players" });
  });
});

describe("site search", () => {
  it("finds the page by its question", () => {
    expect(listed("who should i start")[0]?.href).toBe("/app/start/");
  });
});
