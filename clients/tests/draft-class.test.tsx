/** The draft class page (#2234): words, ordering, and what shows when a test was skipped. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ClassPlayer, DraftClass } from "../src/core/api.gen";
import { DraftClassApp } from "../src/draftclass/DraftClassApp";
import { loadClass, type ClassFetch } from "../src/draftclass/load";
import { arranged } from "../src/draftclass/sorting";
import { becameWords, beaten, clubName, pickedWords, sizeWords } from "../src/draftclass/words";

afterEach(cleanup);

const player = (name: string, more: Partial<ClassPlayer> = {}): ClassPlayer => ({
  name,
  position: "QB",
  college: "State",
  height: 76,
  weight: 220,
  round: 1,
  pick: 1,
  club: "LVR",
  tests: [],
  alike: [],
  teammates: [],
  sleeperId: null,
  ...more,
});

const ran = (value: number, betterThan: number | null = 84) => ({
  test: "forty",
  value,
  betterThan,
});

const CLASS: DraftClass = {
  year: 2026,
  years: [2026, 2025],
  players: [
    player("Slow Joe", {
      pick: 40,
      round: 2,
      club: "KAN",
      tests: [ran(4.9, 10)],
      teammates: ["Old Hand", "Second"],
    }),
    player("Quick Sam", {
      tests: [ran(4.5)],
      alike: [
        {
          name: "Old Ben",
          year: 2015,
          round: null,
          pick: null,
          club: null,
          games: null,
          starts: null,
          proBowls: null,
        },
      ],
    }),
    player("No Run", { pick: null, round: null, club: null }),
  ],
};

const answering =
  (body: unknown, status = 200): ClassFetch =>
  () =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));

describe("the words", () => {
  it("says size, pick, percent and what became of a man", () => {
    expect(sizeWords({ height: 73, weight: 210 })).toBe("6-1 · 210 lb");
    expect(sizeWords({ height: null, weight: null })).toBe("");
    expect(pickedWords({ round: 1, pick: 3, club: "GNB" })).toBe("Round 1, pick 3 · Packers");
    expect(pickedWords({ round: null, pick: null, club: null })).toBe("Not drafted");
    expect(clubName("Kansas City Chiefs")).toBe("Kansas City Chiefs");
    expect(beaten(ran(4.4), "WR")).toBe("quicker than 84% of receivers since 2000");
    expect(beaten(ran(4.4, null), "WR")).toBeNull();
    expect(becameWords(CLASS.players[1]!.alike[0]!)).toBe("No NFL games on record");
    expect(becameWords({ ...CLASS.players[1]!.alike[0]!, games: 1, starts: 2, proBowls: 1 })).toBe(
      "1 game, 2 seasons as a starter, 1 Pro Bowl",
    );
  });
});

describe("the order", () => {
  const names = (order: Parameters<typeof arranged>[1]) =>
    arranged(CLASS.players, order).flatMap(([, list]) => list.map((p) => p.name));

  it("puts who did not run last, whichever way the test counts", () => {
    expect(names("forty")).toEqual(["Quick Sam", "Slow Joe", "No Run"]);
    expect(names("picked")).toEqual(["Quick Sam", "Slow Joe", "No Run"]);
    expect(names("name")).toEqual(["No Run", "Quick Sam", "Slow Joe"]);
  });

  it("groups by club, those without one after", () => {
    expect(arranged(CLASS.players, "club").map(([club]) => club)).toEqual(["KAN", "LVR", ""]);
  });
});

describe("the page", () => {
  const show = (fetch: ClassFetch) =>
    render(<DraftClassApp serverUrl="https://example.test" fetch={fetch} />);

  it("shows the quarterbacks, a skipped test in words and the three built alike", async () => {
    show(answering(CLASS));
    await screen.findByText("Quick Sam");
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(3);
    expect(screen.getByText("No combine tests: didn't run.")).toBeTruthy();
    fireEvent.click(screen.getByText("Players built like Quick Sam"));
    expect(screen.getByText("Old Ben")).toBeTruthy();
    expect(screen.getByText(/not a forecast/)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("group", { name: "Position" })).getByText("TE"));
    expect(screen.getByText("No tight ends are in this class yet.")).toBeTruthy();
  });

  it("names who else plays the position on the drafting club, when the server says", async () => {
    show(answering(CLASS));
    await screen.findByText("Also at QB on the Chiefs now: Old Hand, Second");
    expect(screen.getAllByText(/^Also at /)).toHaveLength(1);
  });

  it("sends the remembered key, so the answer can name teammates", async () => {
    const fetch = vi.fn(answering(CLASS));
    render(<DraftClassApp serverUrl="https://example.test" fetch={fetch} token="key" />);
    await screen.findByText("Quick Sam");
    expect(fetch).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ headers: { Authorization: "Bearer key" } }),
    );
  });

  it("opens a man Sleeper's list holds from his face, and leaves the others as initials", async () => {
    const [slow, ...rest] = CLASS.players;
    show(answering({ ...CLASS, players: [{ ...slow!, sleeperId: "9" }, ...rest] }));
    const face = await screen.findByRole("button", { name: "Slow Joe, player details" });
    expect(face.querySelector(".op-pic")).not.toBeNull();
    expect(screen.getAllByRole("button", { name: /player details/ })).toHaveLength(1);
    expect(screen.getByText("QS")).toBeTruthy();
  });

  it("asks for another year when one is chosen", async () => {
    const fetch = vi.fn(answering(CLASS));
    show(fetch);
    await screen.findByText("Quick Sam");
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2025" } });
    await waitFor(() =>
      expect(fetch).toHaveBeenLastCalledWith(
        "https://example.test/api/v1/draft-class?year=2025",
        expect.anything(),
      ),
    );
  });

  it("offers no order by pick before anyone is drafted", async () => {
    const before = { ...CLASS, players: CLASS.players.map((p) => ({ ...p, round: null })) };
    show(answering(before));
    await screen.findByText("Quick Sam");
    const orders = [...screen.getByLabelText("Order by").querySelectorAll("option")];
    expect(orders.map((o) => o.textContent)).not.toContain("Draft pick");
  });

  it("says when the read failed, and when nothing is read yet", async () => {
    show(answering({}, 503));
    expect(await screen.findByRole("alert")).toBeTruthy();
    cleanup();
    show(answering({ year: null, years: [], players: [] }));
    expect(await screen.findByText(/isn't read yet/)).toBeTruthy();
    expect(await loadClass(() => Promise.reject(new Error("x")), "", null)).toHaveProperty(
      "failed",
    );
  });
});
