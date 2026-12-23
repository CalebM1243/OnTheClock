import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerTag } from "../src/core/tags";
import type { TextStore } from "../src/dashboard/remembered";
import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);

const DRAFT = `practice-${"ab12".repeat(8)}`;
const STATE = {
  draftId: DRAFT,
  slot: 3,
  managerId: "m3",
  teams: 8,
  rounds: 15,
  picksMade: 2,
  totalPicks: 120,
  complete: false,
  yourTurn: true,
  clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
  clockTeam: "You",
  recent: [],
  mine: [],
  leaguemates: [],
  notes: [],
  auction: null,
};

const memory = (): TextStore => {
  const data: Record<string, string> = {};
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
};

const fetchStub: PracticeFetch = (url) =>
  Promise.resolve({
    status: url.includes("/players") ? 200 : 201,
    json: () => Promise.resolve(url.includes("/players") ? { players: [] } : STATE),
  });

async function start(loadTags?: (token: string) => Promise<readonly PlayerTag[] | null>) {
  const channels: unknown[] = [];
  render(
    <PracticeApp
      serverUrl="https://otc.example"
      storage={memory()}
      fetch={fetchStub}
      {...(loadTags ? { loadTags } : {})}
      createClient={(options) => {
        channels.push(options);
        return { start: () => undefined, stop: () => undefined, retry: () => undefined };
      }}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
  await screen.findByText("You're on the clock.");
  return channels;
}

describe("practice drafts and the prep-board tags", () => {
  it("reads the tags once a draft is open", async () => {
    const load = vi.fn(() =>
      Promise.resolve([{ playerId: "9509", tag: "target" as const, note: "" }]),
    );
    await start(load);
    await waitFor(() => expect(load).toHaveBeenCalledTimes(1));
  });

  it.each([
    ["a failing request", () => Promise.reject(new Error("down"))],
    ["an unreadable answer", () => Promise.resolve(null)],
  ])("works as before with %s", async (_name, load) => {
    const channels = await start(load);
    await waitFor(() => expect(channels).toHaveLength(1));
    expect(screen.queryByText(/error/i)).toBeNull();
  });

  it("works without a tags reader", async () => {
    const channels = await start();
    await waitFor(() => expect(channels).toHaveLength(1));
  });
});
