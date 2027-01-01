import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { again, copyOf, kept, loadHandCopy, saveHandCopy } from "../src/practice/hand-copy";
import { HandSales } from "../src/practice/HandSales";
import type { Client, PracticeSettings, PracticeState } from "../src/practice/load";
import { teamMeant } from "../src/practice/sale-team";

afterEach(cleanup);

const DRAFT = `practice-${"ab".repeat(16)}`;
const TEAMS = [
  { slot: 1, name: "Team 1" },
  { slot: 2, name: "Robins" },
  { slot: 3, name: "You" },
  { slot: 12, name: "Team 12" },
];

const sale = { number: 1, playerId: "3", name: "Back One", position: "RB", slot: 2, price: 40 };

const state = (sales: (typeof sale)[] = [], complete = false): PracticeState =>
  ({
    draftId: DRAFT,
    byHand: true,
    slot: 3,
    picksMade: sales.length,
    sales,
    entered: [],
    complete,
    canUndo: sales.length > 0,
    notes: [],
    auction: { budget: 200 },
    leaguemates: TEAMS.map((team) => ({ ...team, budgetLeft: 200, spotsLeft: 15 })),
  }) as unknown as PracticeState;

interface Sent {
  readonly path: string;
  readonly body: unknown;
}

function api(sent: Sent[]): Client {
  return {
    baseUrl: "http://127.0.0.1:8000",
    token: "t",
    fetch: (url, init) => {
      const path = url.split(DRAFT)[1] ?? url;
      sent.push({ path, body: init.body === undefined ? null : JSON.parse(init.body) });
      const players = [{ playerId: "7", name: "Passer Two", position: "QB", nflTeam: "BUF" }];
      const body = path.startsWith("/players") ? { players } : state([sale]);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    },
  };
}

function page(draft: PracticeState, sent: Sent[]) {
  const sender = {
    busy: false,
    problem: null,
    setProblem: vi.fn(),
    send: vi.fn((call: () => Promise<unknown>) => void call()),
  };
  render(
    <HandSales
      api={api(sent)}
      draft={draft}
      sender={sender}
      said={{ playerId: "7", words: "Bid up to $38" }}
      onNew={() => undefined}
      onGone={() => undefined}
    />,
  );
  return sender;
}

const type = (label: string, value: string) =>
  fireEvent.input(screen.getByLabelText(label), { target: { value } });
const focused = () => document.activeElement;
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("who won him", () => {
  it.each([
    ["2", 2],
    ["12", 12],
    ["me", 3],
    ["rob", 2],
    ["team 1", 1],
    ["bin", 2],
    ["", undefined],
    ["9", undefined],
    ["nobody", undefined],
  ])("%s is team %s", (typed, slot) => {
    expect(teamMeant(typed, TEAMS, 3)?.slot).toBe(slot);
  });
});

describe("an auction by hand", () => {
  it("goes from the name to the winner to the price by Enter, and records the sale", async () => {
    const sent: Sent[] = [];
    page(state([sale]), sent);
    type("Player up for bids", "pass");
    const name = screen.getByLabelText("Player up for bids");
    await vi.waitFor(() => expect(screen.getAllByText("Passer Two (QB, BUF)")).toHaveLength(2));
    fireEvent.submit(name.closest("form") as HTMLFormElement);
    await vi.waitFor(() => expect(focused()).toBe(screen.getByLabelText("Who won him?")));
    expect(sent.find((s) => s.path === "/block")?.body).toEqual({ playerId: "7" });
    expect(screen.getByText("Bid up to $38")).toBeTruthy();
    const form = screen.getByRole("form", { name: "Sold" });
    type("Who won him?", "rob");
    fireEvent.submit(form);
    expect(focused()).toBe(screen.getByLabelText("Price in dollars"));
    type("Price in dollars", "31");
    fireEvent.submit(form);
    await vi.waitFor(() => expect(screen.queryByRole("form", { name: "Sold" })).toBeNull());
    expect(sent.find((s) => s.path === "/sale")?.body).toEqual({
      playerId: "7",
      slot: 2,
      price: 31,
      saleNo: 2,
    });
    expect(focused()).toBe(name);
  });

  it("fixes an earlier sale in place, and undoes the last one", async () => {
    const sent: Sent[] = [];
    page(state([sale]), sent);
    press("Fix sale 1, Back One");
    await vi.waitFor(() => expect(focused()).toBe(screen.getByLabelText("Price in dollars")));
    type("Price in dollars", "45");
    press("Save the fix");
    await vi.waitFor(() => expect(sent.some((s) => s.path === "/sale")).toBe(true));
    expect(sent.find((s) => s.path === "/sale")?.body).toEqual({
      playerId: "3",
      slot: 2,
      price: 45,
      saleNo: 1,
    });
    press("Undo Back One");
    await vi.waitFor(() => expect(sent.some((s) => s.path === "/undo")).toBe(true));
    expect(sent.find((s) => s.path === "/undo")?.body).toEqual({ lastPickNo: 1 });
  });

  const putUp = async () => {
    type("Player up for bids", "pass");
    await vi.waitFor(() => expect(screen.getAllByText("Passer Two (QB, BUF)")).toHaveLength(2));
    const name = screen.getByLabelText("Player up for bids");
    fireEvent.submit(name.closest("form") as HTMLFormElement);
    type("Who won him?", "rob");
    type("Price in dollars", "12");
  };
  const value = (label: string) => screen.getByLabelText<HTMLInputElement>(label).value;
  const upAgain = () => {
    expect(screen.getByRole("form", { name: "Sold" }).textContent).toContain("Passer Two");
    expect(value("Who won him?")).toBe("rob");
    expect(value("Price in dollars")).toBe("12");
  };

  it("brings back the player who was up after fixing an earlier sale, or giving up", async () => {
    const sent: Sent[] = [];
    page(state([sale]), sent);
    await putUp();
    press("Fix sale 1, Back One");
    press("Cancel");
    upAgain();
    press("Fix sale 1, Back One");
    type("Price in dollars", "45");
    press("Save the fix");
    await vi.waitFor(() => expect(screen.queryByRole("form", { name: "Sold" })).not.toBeNull());
    upAgain();
    expect(sent.filter((s) => s.path === "/block").at(-1)?.body).toEqual({ playerId: "7" });
  });

  it("keeps the player up through an undo", async () => {
    const sent: Sent[] = [];
    page(state([sale]), sent);
    await putUp();
    press("Undo Back One");
    await vi.waitFor(() => expect(sent.some((s) => s.path === "/undo")).toBe(true));
    await Promise.resolve();
    upAgain();
  });

  it("says what is missing and sends nothing", () => {
    const sent: Sent[] = [];
    const sender = page(state(), sent);
    press("Someone not on this list");
    const form = screen.getByRole("form", { name: "Sold" });
    fireEvent.submit(form);
    expect(sender.setProblem).toHaveBeenLastCalledWith("Say who won him: a team's name or number.");
    fireEvent.click(screen.getByRole("button", { name: /Robins/ }));
    press("Sold"); // with no price yet it moves to the price
    expect(focused()).toBe(screen.getByLabelText("Price in dollars"));
    type("Price in dollars", "a lot");
    press("Sold");
    expect(sender.setProblem).toHaveBeenLastCalledWith("Type the price in whole dollars.");
    expect(sent.some((s) => s.path === "/sale")).toBe(false);
  });

  it("offers no fix once every spot is sold", () => {
    page(state([sale], true), []);
    expect(screen.queryByRole("button", { name: /^Fix/ })).toBeNull();
    expect(screen.queryByLabelText("Player up for bids")).toBeNull();
  });

  it("keeps the sales in the browser and starts again from them", () => {
    const data: Record<string, string> = {};
    const storage = {
      getItem: (key: string) => data[key] ?? null,
      setItem: (key: string, value: string) => void (data[key] = value),
    };
    const settings = { mode: "byHand", draftType: "auction" } as PracticeSettings;
    saveHandCopy(storage, copyOf(state([sale]), settings));
    const copy = loadHandCopy(storage);
    if (copy === null) throw new Error("nothing kept");
    expect(kept(copy)).toBe(1);
    expect(again(copy)).toEqual({ ...settings, sales: [{ player: "3", slot: 2, price: 40 }] });
    saveHandCopy(storage, { ...copy, sales: [{ player: "3" } as never] });
    expect(loadHandCopy(storage)).toBeNull();
  });
});
