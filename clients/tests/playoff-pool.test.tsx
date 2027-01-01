import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffPoolOut, PoolPlayerOut } from "../src/core/api.gen";
import type { PoolFetch } from "../src/playoffpool/load";
import { PoolApp } from "../src/playoffpool/PoolApp";
import { readTaken, takenKey } from "../src/playoffpool/taken";
import { bestLeft, clubLine, WAITING } from "../src/playoffpool/words";

afterEach(cleanup);

const player = (id: string, position: string, expected: number): PoolPlayerOut => ({
  playerId: id,
  name: `Player ${id}`,
  position,
  team: "KC",
  perGame: 10,
  games: 8,
  gamesLeft: expected / 10,
  expected,
  injury: id === "2" ? "Questionable" : null,
  final: 0.18,
  out: false,
});

const POOL: PlayoffPoolOut = {
  season: 2026,
  status: "open",
  champion: null,
  clubs: [
    {
      team: "KC",
      conference: "AFC",
      seed: 1,
      out: false,
      gamesLeft: 2,
      divisional: 1,
      conferenceFinal: 0.7,
      superBowl: 0.18,
      champion: 0.1,
    },
  ],
  players: [player("1", "RB", 30), player("2", "QB", 25), player("3", "RB", 20)],
};

class Store {
  readonly data = new Map<string, string>([["ontheclock.dashboard.v1", '{"token":"k"}']]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const answering =
  (body: unknown, status = 200, asked: string[] = []): PoolFetch =>
  (url) => {
    asked.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };

const draw = (fetch: PoolFetch, storage = new Store()) =>
  render(<PoolApp serverUrl="https://x.test" storage={storage} fetch={fetch} />);

describe("the playoff pool page", () => {
  it("shows a club's mark, and the face and colored position of the best left", async () => {
    draw(answering(POOL));
    await screen.findByText("Player 1", { selector: ".pp-who strong" });
    expect(document.querySelectorAll(".pp-clubs .ont-logo").length).toBe(POOL.clubs.length);
    const best = document.querySelector(".pp-best li");
    expect(best?.querySelector(".op-pic")).toBeTruthy();
    expect(best?.querySelector(".op-pos")?.getAttribute("data-pos")).toBeTruthy();
  });

  it("lists the players with their games and the chance of the final", async () => {
    draw(answering(POOL));
    await screen.findByText("Player 1", { selector: ".pp-who strong" });
    expect(screen.getByText(/KC · 10\.0 a game · 3\.0 games · in the final 18%/)).toBeTruthy();
    expect(screen.getByText("Questionable")).toBeTruthy();
    expect(screen.getByText(/Our estimate/)).toBeTruthy();
  });

  it("keeps who is taken on the device and moves the best left on", async () => {
    const storage = new Store();
    draw(answering(POOL), storage);
    const best = (await screen.findByRole("heading", { name: "Best left" })).parentElement!;
    expect(within(best).getByText("Player 1")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Taken.*Player 1/ }));
    expect(within(best).queryByText("Player 1")).toBeNull();
    expect(within(best).getByText("Player 3")).toBeTruthy();
    expect([...readTaken(storage, 2026)]).toEqual(["1"]);
    fireEvent.click(screen.getByRole("checkbox", { name: /Taken.*Player 1/ }));
    expect(storage.getItem(takenKey(2026))).toBe("[]");
  });

  it("shows one position, and asks again for another scoring", async () => {
    const asked: string[] = [];
    draw(answering(POOL, 200, asked));
    await screen.findByRole("heading", { name: "Best left" });
    fireEvent.click(screen.getByRole("button", { name: "QB" }));
    expect(screen.queryByRole("checkbox", { name: /Taken.*Player 1/ })).toBeNull();
    expect(screen.getByRole("checkbox", { name: /Taken.*Player 2/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Standard" }));
    await screen.findByRole("heading", { name: "Best left" });
    expect(asked.map((url) => url.split("=")[1])).toEqual(["ppr", "std"]);
  });

  it("lists nobody to take once the Super Bowl is over", async () => {
    draw(answering({ ...POOL, status: "over", champion: "SEA" }));
    expect(await screen.findByText("SEA won the Super Bowl.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Clubs" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Best left" })).toBeNull();
    expect(screen.queryByRole("heading", { name: /Expected points/ })).toBeNull();
  });

  it("says when it opens, and when it couldn't load", async () => {
    draw(answering({ ...POOL, status: "waiting", clubs: [], players: [] }));
    await screen.findByText(WAITING);
    cleanup();
    draw(answering({}, 503));
    await screen.findByRole("button", { name: /Try again/ });
  });

  it("says who won it, not the chance of it", () => {
    const won = { ...POOL.clubs[0]!, gamesLeft: 0, superBowl: 1, champion: 1 };
    expect(clubLine(won)).toBe("won it");
  });

  it("names nobody as the best left at a position where all are taken or out", () => {
    const out = { ...player("9", "TE", 0), out: true };
    expect(bestLeft([out, player("1", "RB", 5)], new Set(["1"]))).toEqual([]);
  });
});
