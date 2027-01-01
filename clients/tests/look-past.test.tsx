/** Looking a name up past the first players of an auction's sheet (#1683). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { findPast, readFound, type LookPast } from "../src/core/find-past";
import { buildView } from "../src/core/view";
import { Finds } from "../src/extension/finds";
import { readToWorker } from "../src/extension/protocol";
import { DraftRelay } from "../src/extension/relay";
import { FIND_WAIT_MS, LookPastContext } from "../src/ui/FurtherDown";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionOption, auctionState } from "./helpers";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const listed = Array.from({ length: 30 }, (_, i) => auctionOption(`a${i + 1}`, 40 - i, 30));
const deep = { ...auctionOption("z9", 2, 6), name: "Jalen Deep" };

function panel(look: LookPast | undefined, options = listed) {
  const view = buildView(auctionState({ options }), 7, NOW);
  return (
    <LookPastContext.Provider value={look}>
      <Panel view={view} onChooseSlot={vi.fn()} onRetry={vi.fn()} />
    </LookPastContext.Provider>
  );
}

const type = (value: string) =>
  fireEvent.input(screen.getByRole("searchbox"), { target: { value } });
const wait = () =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(FIND_WAIT_MS);
  });

describe("the auction's finder past the first players", () => {
  it("asks once the typing stops, says it is looking, and shows the rows", async () => {
    const look = vi.fn<LookPast>(() => Promise.resolve([deep]));
    render(panel(look));
    type("deep");
    expect(screen.getByText("Looking…")).toBeTruthy();
    expect(screen.queryByText(/Nobody by that name/)).toBeNull();
    expect(look).not.toHaveBeenCalled();
    await wait();
    expect(look).toHaveBeenCalledExactlyOnceWith("deep");
    expect(screen.getByText("Further down the sheet")).toBeTruthy();
    expect(screen.getByText("Jalen Deep")).toBeTruthy();
  });

  it("tags a hurt player found there", async () => {
    const base = auctionState({ options: listed });
    const advice = structuredClone(base.advice!) as any;
    advice.injuries = { ...advice.injuries, "sleeper:z9": "Out" };
    const view = buildView({ ...base, advice }, 7, NOW);
    render(
      <LookPastContext.Provider value={() => Promise.resolve([deep])}>
        <Panel view={view} onChooseSlot={vi.fn()} onRetry={vi.fn()} />
      </LookPastContext.Provider>,
    );
    type("deep");
    await wait();
    const row = screen.getByText("Jalen Deep").closest('[role="row"]')!;
    expect(row.textContent).toMatch(/Out|O\b/);
  });

  it("doesn't ask for two letters, or for a name the list holds", async () => {
    const look = vi.fn<LookPast>(() => Promise.resolve([]));
    render(panel(look));
    type("qq");
    await wait();
    type("Player a3");
    await wait();
    expect(look).not.toHaveBeenCalled();
  });

  it("says nobody only once the server has, and says when it can't be reached", async () => {
    render(panel(() => Promise.resolve([])));
    type("zzzz");
    await wait();
    expect(screen.getByText("Nobody by that name in our lists")).toBeTruthy();
    cleanup();
    render(panel(() => Promise.resolve(null)));
    type("zzzz");
    await wait();
    expect(screen.getByText("Couldn't look past the first players. Try again.")).toBeTruthy();
  });

  it("asks again after a sale and drops the late answer", async () => {
    const answers: ((rows: (typeof deep)[]) => void)[] = [];
    const look: LookPast = () => new Promise((resolve) => answers.push(resolve));
    const view = render(panel(look));
    type("deep");
    await wait();
    view.rerender(panel(look, listed.slice(1)));
    await wait();
    expect(answers).toHaveLength(2);
    await act(() => {
      answers[0]!([deep]);
      return Promise.resolve();
    });
    expect(screen.getByText("Looking…")).toBeTruthy();
    await act(() => {
      answers[1]!([{ ...deep, name: "Jalen Later" }]);
      return Promise.resolve();
    });
    expect(screen.getByText("Jalen Later")).toBeTruthy();
  });

  it("says the player is not listed where nothing can ask, unless the list is whole", () => {
    render(panel(undefined));
    type("zzzz");
    expect(screen.getByText("Not among the 30 players listed here.")).toBeTruthy();
    cleanup();
    render(panel(undefined, listed.slice(0, 4)));
    type("zzzz");
    expect(screen.getByText("Nobody by that name in our lists")).toBeTruthy();
  });
});

describe("asking for the rows", () => {
  const reply = (status: number, body: unknown) =>
    vi.fn(() => Promise.resolve({ status, json: () => Promise.resolve(body) }));

  it("sends the team and the name, and reads only what looks like rows", async () => {
    const fetchFn = reply(200, { engineVersion: 3, rows: [deep] });
    const rows = await findPast(fetchFn, "https://x.test", "key", "123", 7, "Deep Jr");
    expect(rows).toEqual([deep]);
    const [url] = fetchFn.mock.calls[0] as unknown as [string];
    expect(url).toBe("https://x.test/api/v1/sleeper/drafts/123/find?slot=7&name=Deep+Jr");
    expect(await findPast(reply(409, {}), "https://x.test", "", "1", 1, "abc")).toBeNull();
    expect(readFound({ rows: [{ name: "x" }] })).toBeNull();
    expect(readFound({})).toBeNull();
    expect(readFound(null)).toBeNull();
  });

  it("matches each answer to its question, and gives up on one that never comes", async () => {
    const finds = new Finds();
    const asked: number[] = [];
    const first = finds.ask((ask) => asked.push(ask) > 0);
    const second = finds.ask((ask) => asked.push(ask) > 0);
    finds.answer(asked[1]!, [deep]);
    expect(await second).toEqual([deep]);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(await first).toBeNull();
    expect(await finds.ask(() => false)).toBeNull();
  });

  it("is checked by the worker before it is acted on", () => {
    const good = { kind: "find", ask: 1, slot: 7, name: "deep" };
    expect(readToWorker(good)).toEqual(good);
    for (const bad of [{ slot: 0 }, { name: "ab" }, { name: 4 }, { ask: "1" }])
      expect(readToWorker({ ...good, ...bad })).toBeNull();
  });

  it("goes through the worker for the draft the page watches", async () => {
    const urls: string[] = [];
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://x.test", token: "tok" }),
      openSettings: () => undefined,
      createClient: () =>
        ({ start() {}, stop() {}, retry() {}, offline() {}, online() {} }) as never,
      fetchTags: (url) => {
        urls.push(url);
        return Promise.resolve({ status: 200, json: () => Promise.resolve({ rows: [deep] }) });
      },
    });
    const posted: unknown[] = [];
    const page = { postMessage: (m: unknown) => posted.push(m), disconnect() {} };
    relay.connected(page);
    relay.received(page, { kind: "find", ask: 1, slot: 7, name: "deep" });
    await vi.advanceTimersByTimeAsync(0);
    expect(posted).toContainEqual({ kind: "found", ask: 1, rows: null }); // nothing watched
    relay.received(page, { kind: "watch", draftId: "123", slot: 7 });
    await vi.advanceTimersByTimeAsync(0);
    relay.received(page, { kind: "find", ask: 2, slot: 7, name: "deep" });
    await vi.advanceTimersByTimeAsync(0);
    expect(urls.some((url) => url.includes("/drafts/123/find?"))).toBe(true);
    expect(posted).toContainEqual({ kind: "found", ask: 2, rows: [deep] });
  });
});
