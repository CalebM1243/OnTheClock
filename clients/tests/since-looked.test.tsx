/** "Since you last looked" (issue #2708): the card. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { SinceLooked } from "../src/board/SinceLooked";
import { askSince, sayGotIt, type ChangedPlayerOut } from "../src/board/since-load";
import { changeWords, countWords } from "../src/board/since-words";

afterEach(cleanup);

const player = (over: Partial<ChangedPlayerOut>): ChangedPlayerOut => ({
  playerId: "1",
  name: "Ann Back",
  position: "RB",
  team: "DEN",
  day: "2027-07-10",
  movedClub: null,
  injury: null,
  place: null,
  ...over,
});

const moved = player({ movedClub: { before: "NYJ", after: "DEN" } });
const hurt = player({
  playerId: "2",
  name: "Bo Wide",
  injury: { before: "Questionable", after: "Out" },
});
const rose = player({
  playerId: "3",
  name: "Cy End",
  place: { before: 2, after: 1, position: "RB", club: "DEN" },
});

interface Asked {
  readonly url: string;
  readonly method: string;
}

function server(answer: Record<string, unknown>) {
  const asked: Asked[] = [];
  let noted = false;
  const fetch: BoardFetch = (url, init) => {
    asked.push({ url, method: init.method ?? "GET" });
    if (url.endsWith("/got-it")) {
      noted = true;
      return Promise.resolve({ status: 204, json: () => Promise.resolve(null) });
    }
    const now = noted ? { ...answer, since: "2027-07-20", players: [] } : answer;
    return Promise.resolve({ status: 200, json: () => Promise.resolve(now) });
  };
  return { fetch, asked };
}

const OUT = { since: "2027-07-04", off: false, hasList: true, players: [moved, hurt, rose] };

const open = (answer: Record<string, unknown>) => {
  const s = server(answer);
  render(
    <SinceLooked
      serverUrl="https://otc.example"
      token="t"
      fetch={s.fetch}
      now={() => Date.parse("2027-07-20T12:00:00Z")}
    />,
  );
  return s.asked;
};

describe("without a list", () => {
  const OFF = { since: "2027-07-04", off: false, hasList: false, players: [] };
  const card = (listed: boolean) => (
    <SinceLooked serverUrl="" token="t" fetch={fetch} listed={listed} />
  );
  const { fetch } = server(OFF);

  it("offers to make one, until the page has a player on it", async () => {
    const { rerender } = render(card(false));
    expect(await screen.findByRole("link", { name: "Make your list" })).toBeTruthy();
    rerender(card(true));
    expect(screen.queryByRole("link", { name: "Make your list" })).toBeNull();
    expect(screen.getByText(/players on your list will show here/)).toBeTruthy();
  });
});

describe("the words", () => {
  it("says each kind of change plainly, two of them in one line", () => {
    expect(changeWords(moved)).toBe("Now with Denver.");
    expect(changeWords(hurt)).toBe("Questionable to Out.");
    expect(changeWords(rose)).toBe("2nd to 1st among Denver's running backs.");
    expect(changeWords({ ...moved, injury: { before: null, after: "Out" } })).toBe(
      "Now with Denver. Now listed as Out.",
    );
    expect(changeWords(player({ injury: { before: "Out", after: null } }))).toBe(
      "No longer listed as hurt.",
    );
    expect(changeWords(player({ movedClub: { before: "DEN", after: null } }))).toBe("No club now.");
    expect(
      changeWords(player({ place: { before: null, after: 2, position: "WR", club: "KC" } })),
    ).toBe("Now 2nd among Kansas City's wide receivers.");
    expect(
      changeWords(player({ place: { before: 1, after: null, position: "QB", club: "KC" } })),
    ).toBe("Off the chart of Kansas City's quarterbacks.");
  });

  it("counts what changed since the day", () => {
    expect(countWords(3, "2027-07-04")).toBe("3 changes on your list since July 4.");
    expect(countWords(1, "2027-07-04")).toBe("1 change on your list since July 4.");
    expect(countWords(0, "2027-07-04")).toBe("Nothing changed on your list since July 4.");
  });
});

describe("the card", () => {
  it("lists exactly the changed players and clears them on Got it", async () => {
    const asked = open(OUT);
    await screen.findByText("3 changes on your list since July 4.");
    expect(document.querySelectorAll(".ot-since li")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    await screen.findByText("Nothing changed on your list since July 20.");
    expect(asked.some((a) => a.method === "POST" && a.url.endsWith("/since/got-it"))).toBe(true);
    screen.getByRole("button", { name: "Show the last two weeks" });
  });

  it("can always go back two weeks", async () => {
    const asked = open(OUT);
    fireEvent.click(await screen.findByRole("button", { name: "Show the last two weeks" }));
    await waitFor(() => expect(asked.some((a) => a.url.endsWith("?from=2027-07-06"))).toBe(true));
  });

  it("shows six rows, then all of them", async () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ ...moved, playerId: String(i + 1) }));
    open({ ...OUT, players: many });
    await screen.findByText("8 changes on your list since July 4.");
    expect(document.querySelectorAll(".ot-since li")).toHaveLength(6);
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    await waitFor(() => expect(document.querySelectorAll(".ot-since li")).toHaveLength(8));
  });

  it("asks for a list when there is none", async () => {
    open({ ...OUT, hasList: false, players: [] });
    const link = await screen.findByRole("link", { name: "Make your list" });
    expect(link.getAttribute("href")).toBe("/app/this-or-that/");
  });

  it.each([
    ["while the season runs", { ...OUT, off: true, players: [] }],
    ["on an answer that isn't one", { players: [] }],
  ])("shows nothing %s", async (_, answer) => {
    const asked = open(answer);
    await waitFor(() => expect(asked).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(document.querySelector(".ot-since")).toBeNull();
  });

  it("is quiet when the server refuses or can't be reached", async () => {
    const no: BoardFetch = () => Promise.resolve({ status: 401, json: () => Promise.resolve({}) });
    expect(await askSince(no, "https://otc.example", "t")).toBeNull();
    const down: BoardFetch = () => Promise.reject(new Error("offline"));
    expect(await askSince(down, "https://otc.example", "t")).toBeNull();
    expect(await sayGotIt(down, "https://otc.example", "t")).toBe(false);
    expect(await sayGotIt(no, "https://otc.example", "t")).toBe(false);
  });
});
