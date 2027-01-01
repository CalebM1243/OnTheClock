/** "Prizes" (issue #2207), on a made-up league. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PrizeRowOut, PrizeSetup, PrizesOut } from "../src/core/api.gen";
import { prizesTab } from "../src/league/Prizes";
import { formOf, setupOf, whole } from "../src/league/prizes-form";
import { loadPrizes, savePrizes } from "../src/league/prizes-load";
import { chatText, moneyLines, resultOf } from "../src/league/prizes-words";
import type { TabProps } from "../src/league/types";

afterEach(cleanup);

const row = (more: Partial<PrizeRowOut>): PrizeRowOut => ({
  kind: "weekly",
  amount: 5,
  winners: [],
  week: null,
  open: false,
  value: null,
  margin: null,
  record: null,
  provisional: false,
  ...more,
});

const SETUP: PrizeSetup = {
  playoffWeeks: false,
  finish: { champion: null, second: null, third: null },
  fee: 50,
  currency: "£",
  paid: [1],
  prizes: [
    { kind: "champion", amount: 60 },
    { kind: "weekly", amount: 5 },
  ],
};

const SAVED: PrizesOut = {
  setup: SETUP,
  teams: [1, 2],
  teamNames: { "1": "Mud Hens", "2": "Night Owls" },
  rows: [
    row({ kind: "champion", amount: 60, open: true }),
    row({ winners: [1, 2], week: 1, value: 101.5 }),
    row({ winners: [2], week: 2, value: 120, provisional: true }),
  ],
  totals: [{ team: 2, won: 7.5 }],
  offered: 130,
  paidIn: 50,
  expectedIn: 100,
  finishKnown: false,
};

const UNSET: PrizesOut = { ...SAVED, setup: null, rows: [], totals: [] };

describe("what the prizes page says", () => {
  it("names a tie as shared and marks a week that may still change", () => {
    const [champion, tied, last] = SAVED.rows;
    expect(resultOf(SAVED, champion!)).toBe("Not decided yet");
    expect(resultOf(SAVED, tied!)).toBe("Mud Hens and Night Owls, 101.5 points, shared by two");
    expect(resultOf(SAVED, last!)).toBe(
      "Night Owls, 120 points. Scores may still change until Thursday",
    );
  });

  it("names who leads while a prize is open", () => {
    const open = (more: Partial<PrizeRowOut>) =>
      resultOf(SAVED, row({ kind: "most_points", winners: [1], open: true, ...more }));
    expect(open({ margin: 31 })).toBe("Mud Hens leads by 31");
    expect(open({ kind: "best_record", record: "9-4" })).toBe("Mud Hens leads, 9-4");
    expect(open({ kind: "last_place" })).toBe("Mud Hens is last now");
  });

  it("says when the prizes and the money paid in differ", () => {
    expect(moneyLines(SAVED)).toEqual([
      "Paid in: £50 of £100.",
      "Prizes add up to £130.",
      "That is £30 more than the league pays in.",
    ]);
    expect(moneyLines({ ...SAVED, offered: 90 })[2]).toBe(
      "That is £10 less than the league pays in.",
    );
  });

  it("leaves who has paid out of the words for the group chat", () => {
    const text = chatText(SAVED);
    expect(text).toContain("Week 1 (£5): Mud Hens and Night Owls");
    expect(text).toContain("Won so far: Night Owls £7.5");
    expect(text).not.toMatch(/paid/i);
  });

  it("keeps whole amounts only", () => {
    expect([whole(""), whole("-3"), whole("7.9"), whole("x")]).toEqual([0, 0, 7, 0]);
    expect(setupOf(formOf(SAVED))).toEqual(SETUP);
  });
});

function server(first: PrizesOut, status = 200) {
  const sent: PrizeSetup[] = [];
  const fetch: TabProps["fetch"] = (_url, init) => {
    if (init?.method === "PUT") {
      sent.push(JSON.parse(String(init.body)) as PrizeSetup);
      return Promise.resolve(new Response(JSON.stringify(SAVED), { status }));
    }
    return Promise.resolve(new Response(JSON.stringify(first)));
  };
  return { sent, fetch };
}

const panel = (fetch: TabProps["fetch"]) =>
  prizesTab.panel({
    serverUrl: "https://otc.test",
    token: "key",
    platform: "espn",
    fetch,
    storage: {
      getItem: (key: string) => (key.includes("espn") && key.includes("league") ? "555" : null),
      setItem: () => undefined,
      removeItem: () => undefined,
    },
  } as unknown as TabProps);

describe("the prizes page", () => {
  it("asks an ESPN route and tells a failed save from a kept one", async () => {
    const { fetch } = server(SAVED, 500);
    const loaded = await loadPrizes(fetch, "https://otc.test", "key", "espn", "555");
    expect(loaded.kind).toBe("ok");
    const saved = await savePrizes(fetch, "https://otc.test", "key", "espn", "555", SETUP);
    expect(saved).toEqual({ ok: false, message: "Not saved. Try again." });
  });

  it("starts with the form, saves what was typed and shows who has won", async () => {
    const { sent, fetch } = server(UNSET);
    render(panel(fetch));
    fireEvent.input(await screen.findByLabelText("Entry fee"), { target: { value: "50" } });
    fireEvent.input(screen.getByLabelText("Champion", { selector: "input" }), {
      target: { value: "60" },
    });
    fireEvent.click(screen.getByLabelText("Night Owls", { selector: "input" }));
    fireEvent.change(screen.getByLabelText("Champion", { selector: "select" }), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByText("Won so far")).toBeTruthy());
    expect(sent[0]).toMatchObject({
      fee: 50,
      paid: [2],
      prizes: [{ kind: "champion", amount: 60 }],
      finish: { champion: 2 },
    });
    expect(screen.getByRole("button", { name: "Copy for the group chat" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
  });
});
