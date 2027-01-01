import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PracticeState } from "../src/practice/load";
import { PastePicks } from "../src/practice/PastePicks";
import type { Client } from "../src/practice/load";

afterEach(cleanup);

const DRAFT = `practice-${"ab".repeat(16)}`;
const draft = (picksMade: number): PracticeState =>
  ({ draftId: DRAFT, picksMade, teams: 10, canUndo: picksMade > 0 }) as PracticeState;

function api(sent: { path: string; body: unknown }[]): Client {
  const entry = {
    players: [
      { playerId: "3", name: "Bijan Robinson", position: "RB", nflTeam: "ATL", taken: false },
      { playerId: "7", name: "Josh Allen", position: "QB", nflTeam: "BUF", taken: false },
      { playerId: "8", name: "Josh Allen", position: "LB", nflTeam: "JAX", taken: false },
    ],
    open: [1, 2, 3].map((n) => ({
      pickNo: n,
      round: 1,
      roundPick: n,
      team: `Team ${n}`,
      isYou: n === 2,
    })),
  };
  return {
    baseUrl: "http://127.0.0.1:8000",
    token: "t",
    fetch: (url, init) => {
      const path = url.split(DRAFT)[1] ?? url;
      sent.push({ path, body: init.body === undefined ? null : JSON.parse(init.body) });
      const body = path === "/entry" ? entry : draft(2);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    },
  };
}

describe("Paste picks", () => {
  it("checks the list, asks about one name, and sends only ids", async () => {
    const sent: { path: string; body: unknown }[] = [];
    const send = vi.fn((call: () => Promise<unknown>) => void call());
    const sender = { busy: false, problem: null, setProblem: vi.fn(), send };
    render(<PastePicks api={api(sent)} draft={draft(0)} sender={sender} />);
    fireEvent.input(screen.getByLabelText("The picks so far, one a line"), {
      target: { value: "Bijan Robinson\nJosh Allen" },
    });
    fireEvent.click(screen.getByText("Check them"));
    const add = await screen.findByRole("button", { name: "Add 2 picks" });
    expect((add as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Josh Allen (QB, BUF)" }));
    fireEvent.click(screen.getByRole("button", { name: "Add 2 picks" }));
    await vi.waitFor(() => expect(sent.some((s) => s.path === "/picks")).toBe(true));
    expect(sent.find((s) => s.path === "/picks")?.body).toEqual({
      playerIds: ["3", "7"],
      pickNo: 1,
    });
  });
});
