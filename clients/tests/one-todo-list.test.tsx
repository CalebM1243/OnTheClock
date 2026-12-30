/** One list of what is left before the draft, on Draft, League and the Board (issue #2779). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { viewAt } from "../src/board/use-view";
import { LIST_TAGS } from "../src/core/my-list";
import { TAGS_PATH, TAG_KINDS } from "../src/core/tags";
import { BeforeDraft, type BeforeDraftProps } from "../src/league/BeforeDraft";
import { NOTES, readDraftReadings } from "../src/site/draft-reading";
import { leftOf } from "../src/site/GetReady";
import { LeftToDo, leftFor } from "../src/site/LeftToDo";
import { DEFAULT_SETUP, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { readyList, rememberFacts, type ReadyInput } from "../src/site/ready";
import type { TextStore } from "../src/dashboard/remembered";

const NOW = new Date(2027, 7, 22, 12, 0, 0).getTime();
const DAY = 86_400_000;

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const setup: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "espn", id: "111", name: "Office Legends" },
  platform: "espn",
  settingsRead: true,
  scoringChecked: true,
  teams: 12,
  slot: 4,
};

function store(): Store {
  const made = new Store();
  saveSetup(made, setup);
  rememberFacts(made, "espn:111", { dateMs: NOW + 5 * DAY, readAt: NOW, drafted: false });
  return made;
}

const input = (listed?: number): ReadyInput => ({
  setup,
  facts: { dateMs: NOW + 5 * DAY, readAt: NOW, drafted: false },
  printed: undefined,
  practicedAt: undefined,
  now: NOW,
  ...(listed === undefined ? {} : { listed }),
});

afterEach(cleanup);

describe("making your list", () => {
  const item = (listed?: number) =>
    readyList(input(listed)).items.find((one) => /your list|on the Board\.$/.test(one.text));

  it("is open with nobody on it, done with someone, and never counted as left", () => {
    expect(item(0)).toMatchObject({ mark: "todo", optional: true, task: "Make your list" });
    expect(item(24)).toMatchObject({ mark: "done", text: "24 players on your list" });
    expect(item(1)?.text).toBe("1 player on your list");
    const unread = leftOf(readyList(input()).items);
    expect(leftOf(readyList(input(0)).items)).toBe(unread);
    expect(leftOf(readyList(input(24)).items)).toBe(unread);
  });

  it("counts the players who are on My list", async () => {
    const notes = TAG_KINDS.map((tag) => ({ playerId: tag, tag, note: "" }));
    const got = await readDraftReadings(
      (url) =>
        Promise.resolve({
          status: url.endsWith("/notes") ? 200 : 500,
          json: () => Promise.resolve([...notes, { playerId: "1", tag: null, note: "a" }]),
        }),
      "",
      "key",
    );
    expect(got).toEqual({ listed: LIST_TAGS.length });
    expect(NOTES).toBe(TAGS_PATH);
  });

  it("sends an empty list to This or that, and one with players to the Board", () => {
    expect(item(0)?.link?.href).toBe("/app/this-or-that/");
    expect(item(3)?.link?.href).toBe("/app/board/#my-list");
  });

  it("is left out until the server has said", () => {
    expect(item()).toBeUndefined();
  });
});

describe("planning your picks", () => {
  const item = (planned?: number, auction = false) =>
    readyList({
      ...input(),
      setup: { ...setup, auction },
      ...(planned === undefined ? {} : { planned }),
    }).items.find((one) =>
      /^Plan |who to take in each round|planned so far|on each roster spot|player so far/.test(
        one.text,
      ),
    );

  it("is done from three rounds with a player, and never counted as left", () => {
    expect(item(2)).toMatchObject({ mark: "todo", optional: true, task: "Plan your picks" });
    expect(item(6)).toMatchObject({ mark: "done", text: "Plan for 6 rounds" });
    expect(leftOf(readyList({ ...input(), planned: 0 }).items)).toBe(
      leftOf(readyList(input()).items),
    );
  });

  it("says what is missing from a plan that was started", () => {
    expect(item(0)?.text).toBe("Optional: choose who to take in each round.");
    expect(item(1)?.text).toBe("Optional: 1 round planned so far. Plan at least 3.");
    expect(item(2)?.text).toBe("Optional: 2 rounds planned so far. Plan at least 3.");
    expect(item(0, true)?.text).toBe(
      "Optional: choose what to spend on each roster spot, and on whom.",
    );
    expect(item(1, true)?.text).toBe(
      "Optional: 1 roster spot has a player so far. Choose for at least 3.",
    );
    expect(item(2, true)?.text).toBe(
      "Optional: 2 roster spots have a player so far. Choose for at least 3.",
    );
  });

  it("leads to the Board's own tabs, at addresses the Board knows", () => {
    for (const one of [item(0), item(6)]) {
      const hash = one?.link?.href.slice("/app/board/".length) ?? "";
      expect(viewAt(hash)).toBe("plan");
    }
    expect(viewAt("#my-list")).toBe("notes");
  });

  it("is left out until the server has said", () => {
    expect(item()).toBeUndefined();
  });

  it("is about money and roster spots for an auction", () => {
    expect(item(2, true)).toMatchObject({ mark: "todo", optional: true, task: "Plan your money" });
    expect(item(6, true)).toMatchObject({ mark: "done", text: "Plan for 6 roster spots" });
  });

  it("reads the plan of the league asked about, counting rounds with a player", async () => {
    const asked: string[] = [];
    const rounds = [{ round: 1, players: [{}] }, { round: 2, players: [] }, { round: 3 }];
    const got = await readDraftReadings(
      (url) => {
        asked.push(url);
        return Promise.resolve({
          status: url.includes("/plans/") ? 200 : 500,
          json: () => Promise.resolve({ rounds }),
        });
      },
      "",
      "key",
      "espn:111",
    );
    expect(got).toEqual({ planned: 1, plannedSpots: 0 });
    expect(asked).toContain("/api/v1/plans/espn%3A111");
  });
});

const shown = (made: Store, listed?: number) =>
  render(
    <LeftToDo
      storage={made}
      league="espn:111"
      read={listed === undefined ? undefined : () => Promise.resolve({ listed })}
      onBoard={() => undefined}
      now={NOW}
    />,
  );

describe("the list on a page", () => {
  it("shows the list to make, with the same count the Board's tag has", async () => {
    const made = store();
    shown(made, 0);
    const link = await screen.findByRole("link", { name: /^Make your list/ });
    expect(link.getAttribute("href")).toBe("/app/this-or-that/");
    const count = leftFor({ storage: made, league: "espn:111" });
    expect(screen.getByRole("heading").textContent).toBe(`${count} things left to do`);
  });

  it("takes no other row's place with a list still to make", async () => {
    const made = store();
    shown(made, 0);
    await screen.findByRole("link", { name: /^Make your list/ });
    const links = screen.getAllByRole("link").map((one) => one.textContent ?? "");
    expect(links.some((words) => words.startsWith("Print your cheat sheet"))).toBe(true);
    expect(links.some((words) => words.startsWith("Practice this draft"))).toBe(true);
  });

  it("puts what is optional after what is counted, and says so", async () => {
    shown(store(), 0);
    await screen.findByRole("link", { name: /^Make your list/ });
    const rows = [...document.querySelectorAll(".otd-rows li[data-mark=todo]")];
    const optional = rows.map((row) => row.textContent?.includes("Optional:"));
    expect(optional).toEqual([...optional].sort());
    const count = Number.parseInt(screen.getByRole("heading").textContent ?? "", 10);
    expect(optional.filter((one) => !one)).toHaveLength(count);
  });

  it("keeps what is done behind its count", async () => {
    shown(store(), 24);
    const summary = await screen.findByText(/\d done/, { selector: "summary" });
    fireEvent.click(summary);
    await waitFor(() => expect(screen.getByText("24 players on your list").tagName).toBe("S"));
    expect(screen.queryByRole("link", { name: /^Make your list/ })).toBeNull();
  });
});

describe("the League page before the draft", () => {
  it("has the same list, with what draft night takes under it", async () => {
    const made = store();
    const answer = (status: number, body: unknown) =>
      Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
    render(
      <BeforeDraft
        tab="week"
        state={{ kind: "pre-draft" } as BeforeDraftProps["state"]}
        leagueId={null}
        espnId="111"
        platform="espn"
        serverUrl="https://draft.example"
        storage={made}
        fetch={(url: string) => (url.endsWith("/board/notes") ? answer(200, []) : answer(404, {}))}
        token="key"
        now={() => NOW}
        onOpenTab={() => undefined}
      />,
    );
    expect(await screen.findByRole("link", { name: /^Make your list/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "The whole list" })).toBeTruthy();
    expect(screen.getByText("On draft night")).toBeTruthy();
    expect(screen.queryByText("Look over the players")).toBeNull();
  });
});
