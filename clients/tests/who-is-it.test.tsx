/** Who is it? (issue #2880): the clues, the four squares, the streak, what is shared and
 * a game played with the keyboard. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Puzzle, PuzzlePlayer } from "../src/core/api.gen";
import { fitting } from "../src/everything/season";
import {
  clues,
  compare,
  lastInitial,
  matching,
  shareText,
  tally,
  words,
} from "../src/whoisit/game";
import { dayNumber, KEY, loadGames, todayLine, type Games } from "../src/whoisit/today";
import { WhoIsItApp } from "../src/whoisit/WhoIsItApp";

afterEach(cleanup);

function player(id: string, name: string, over: Partial<PuzzlePlayer> = {}): PuzzlePlayer {
  return {
    playerId: id,
    name,
    position: "RB",
    clubs: ["JAX"],
    years: [2006, 2007],
    best: 200,
    ...over,
  };
}

const ANSWER = player("00-0000001", "Mort Example Jr.", { best: 297 });
const OTHER = player("00-0000002", "Wes Sample", {
  position: "WR",
  clubs: ["KC"],
  years: [2020],
  best: 310,
});

const PUZZLE: Puzzle = {
  day: 437,
  today: 437,
  date: "2027-03-13",
  answer: {
    ...ANSWER,
    line: "312 carries, 1,391 yards, 16 touchdowns",
    bestYear: 2009,
    bestClub: "JAX",
    seasons: [
      { year: 2009, points: 297 },
      { year: 2010, points: 218.1 },
    ],
    top: 7,
  },
  players: [ANSWER, OTHER],
};

const won = { guesses: ["a"], won: true };
const lost = { guesses: ["a", "b", "c", "d", "e", "f"], won: false };

describe("the rules", () => {
  it("counts days by Central time, wherever it is read", () => {
    expect(dayNumber(new Date("2027-03-14T05:59:00Z"))).toBe(437);
    expect(dayNumber(new Date("2027-03-14T06:01:00Z"))).toBe(438);
    expect(dayNumber(new Date("2026-01-01T12:00:00Z"))).toBe(1);
  });

  it("gives four squares, each in words", () => {
    expect(compare(OTHER, ANSWER)).toEqual({
      position: false,
      club: false,
      years: false,
      best: "lower",
    });
    expect(words(compare(OTHER, ANSWER)).map(([text]) => text)).toEqual([
      "Other position",
      "No club in common",
      "No season overlap",
      "Answer's best was lower",
    ]);
    expect(compare(player("x", "X", { best: 100 }), ANSWER).best).toBe("higher");
  });

  it("gives one clue more for each wrong guess, and no name", () => {
    expect(clues(PUZZLE.answer, 0)).toEqual([]);
    const all = clues(PUZZLE.answer, 5);
    expect(all.map((c) => (c.kind === "text" ? c.text : c.seasons.length))).toEqual([
      "That season was 2009.",
      "He played it for JAX.",
      1,
      "He was among the best 24 at his position in 7 seasons.",
      "His last name starts with E.",
    ]);
    expect(lastInitial("Odell Beckham III")).toBe("B");
  });

  it("keeps a streak through a day not yet played, and ends it on a missed one", () => {
    const games: Games = { "10": won, "11": won };
    expect(tally(games, 12).streak).toBe(2);
    expect(tally(games, 13).streak).toBe(0);
    expect(tally({ ...games, "12": lost }, 12)).toMatchObject({ streak: 0, played: 3, won: 2 });
    expect(tally(games, 12).spread).toEqual([2, 0, 0, 0, 0, 0]);
  });

  it("shares the squares without his name", () => {
    const text = shareText("2027-03-14", [OTHER, ANSWER], ANSWER);
    expect(text).toBe("Who is it? 14 March: 2 of 6\n⬛⬛⬛🔽\n🟩🟩🟩🟩");
    expect(text).not.toContain("Mort");
    expect(shareText("2027-03-14", [OTHER], ANSWER)).toContain("X of 6");
  });

  it("finds names as typed, without marks or case", () => {
    const names = [player("1", "Ja'Marr Chase"), player("2", "Chase Brown")];
    expect(matching(names, "jamarr", []).map((p) => p.playerId)).toEqual(["1"]);
    expect(matching(names, "chase", ["2"])).toHaveLength(1);
    expect(matching(names, "c", [])).toEqual([]);
  });

  it("stands under Good for today from February to July", () => {
    for (const month of [1, 2, 3, 4, 5, 6])
      expect(fitting(new Date(2027, month, 10))).toContain("/app/who-is-it/");
    // August is full with the draft's own pages.
    expect(fitting(new Date(2027, 7, 10))).not.toContain("/app/who-is-it/");
    expect(fitting(new Date(2027, 9, 10))).not.toContain("/app/who-is-it/");
  });
});

function memory(start: Record<string, string> = {}) {
  const kept = { "ontheclock.dashboard.v1": JSON.stringify({ token: "k" }), ...start };
  return {
    kept: kept as Record<string, string>,
    getItem: (key: string) => (kept as Record<string, string>)[key] ?? null,
    setItem: (key: string, value: string) => void ((kept as Record<string, string>)[key] = value),
  };
}

function play(storage = memory(), copied: string[] = []) {
  render(
    <WhoIsItApp
      serverUrl="https://example.test"
      storage={storage}
      fetch={(url) => {
        const day = Number(new URL(url).searchParams.get("day") ?? PUZZLE.today);
        const body = { ...PUZZLE, day };
        return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
      }}
      pick={() => 3}
      copy={(text) => Promise.resolve(void copied.push(text))}
    />,
  );
  return storage;
}

async function guess(name: string): Promise<void> {
  const box = await screen.findByRole("searchbox");
  fireEvent.input(box, { target: { value: name } });
  fireEvent.submit(box.closest("form") as HTMLFormElement);
}

describe("the page", () => {
  it("keeps the keyboard in the box, then takes it to the result", async () => {
    play();
    const box = await screen.findByRole("searchbox");
    fireEvent.input(box, { target: { value: "Wes Sample" } });
    fireEvent.click(await screen.findByRole("button", { name: /Wes Sample/ }), { detail: 0 });
    expect(document.activeElement).toBe(box);
    box.blur();
    await guess("Mort");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Got him in 2 of 6"));
  });

  it("plays a game, keeps it, and copies it without the name", async () => {
    const copied: string[] = [];
    const storage = play(memory(), copied);
    expect(await screen.findByText(/312 carries/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("Mort");
    await guess("Wes Sample");
    expect(await screen.findByText("That season was 2009.")).toBeTruthy();
    await guess("Mort");
    expect(await screen.findByText("Got him in 2 of 6")).toBeTruthy();
    expect(screen.getByRole("link", { name: ANSWER.name }).getAttribute("href")).toBe(
      "/app/seasons/?player=00-0000001",
    );
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    expect(await screen.findByText(/Copied/)).toBeTruthy();
    expect(copied[0]).not.toContain("Mort");
    expect(loadGames(storage)["437"]).toMatchObject({ won: true });
    expect(todayLine(storage, new Date("2027-03-13T18:00:00Z"))).toBe("Today's: 2 of 6");
  });

  it("doesn't count an earlier day played for practice", async () => {
    const storage = play();
    await guess("Mort");
    const before = storage.kept[KEY];
    fireEvent.click(await screen.findByRole("button", { name: "Practice on an earlier one" }));
    await guess("Wes Sample");
    expect(await screen.findByText(/doesn't count/)).toBeTruthy();
    expect(storage.kept[KEY]).toBe(before);
  });

  it("plays where the browser keeps nothing", async () => {
    const storage = memory();
    play({
      ...storage,
      setItem: () => {
        throw new Error("full");
      },
    });
    await guess("Mort");
    expect(await screen.findByText("Got him in 1 of 6")).toBeTruthy();
  });
});
