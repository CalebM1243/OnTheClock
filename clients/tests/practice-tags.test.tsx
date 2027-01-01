import { readFileSync } from "node:fs";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import type { PlayerTag } from "../src/core/tags";
import type { TextStore } from "../src/dashboard/remembered";
import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);

const DRAFT = `practice-${"ab12".repeat(8)}`;
const RECORDED = (
  JSON.parse(readFileSync("tests/fixtures/channel-recorded.json", "utf8")) as { type: string }[]
).filter((m) => m.type !== "report");

const STATE = {
  draftId: DRAFT,
  slot: 2,
  managerId: "m2",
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
  const channels: ChannelOptions[] = [];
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
  it("shows a Target and an Avoid badge in the panel", async () => {
    const tags: PlayerTag[] = [
      { playerId: "sleeper:5", tag: "target", note: "" },
      { playerId: "sleeper:11", tag: "avoid", note: "" },
    ];
    const channels = await start(() => Promise.resolve(tags));
    await waitFor(() => expect(channels).toHaveLength(1));
    for (const message of RECORDED) channels[0]!.onMessage(message as never);
    await screen.findByText("You're on the clock. Best pick: Player 5");
    await waitFor(() => {
      expect(document.querySelector('.otc-tag[data-tag="target"]')?.textContent).toBe("On my list");
      expect(document.querySelector('.otc-tag[data-tag="avoid"]')?.textContent).toBe("Avoid");
    });
  });

  it("shows no badge when the tags can't be read", async () => {
    const channels = await start(() => Promise.resolve(null));
    await waitFor(() => expect(channels).toHaveLength(1));
    for (const message of RECORDED) channels[0]!.onMessage(message as never);
    await screen.findByText("You're on the clock. Best pick: Player 5");
    expect(document.querySelector(".otc-tag")).toBeNull();
  });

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
