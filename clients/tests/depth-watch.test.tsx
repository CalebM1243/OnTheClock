/** Depth chart watch (issue #2707): the page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { DepthWatchApp, type DepthWatchProps } from "../src/depthwatch/DepthWatchApp";
import { askDepth, type DepthChangeOut } from "../src/depthwatch/load";
import { ordinal, placeWords, wayOf } from "../src/depthwatch/words";
import { forgetAccountProbe } from "../src/site/account-probe";

afterEach(cleanup);
beforeEach(forgetAccountProbe);

const SERVER = "https://otc.example";

const store = (token = "k".repeat(24)) => {
  const map = new Map([
    ["ontheclock.dashboard.v1", JSON.stringify({ token, draftId: null, slots: {} })],
  ]);
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
  };
};

const change = (over: Partial<DepthChangeOut>): DepthChangeOut => ({
  playerId: "1",
  name: "Ann Back",
  position: "RB",
  club: "KC",
  wasClub: null,
  before: 3,
  after: 1,
  day: "2027-08-14",
  ...over,
});

const OUT = {
  since: "2027-08-01",
  changes: [
    change({ playerId: "2", name: "Bo Wide", position: "WR", club: "NYJ", day: "2027-08-15" }),
    change({}),
  ],
};

function open(out: unknown = OUT, status = 200, club = "", notes: unknown = []) {
  const fetch = ((url: string) => {
    const order = url.endsWith("/notes/order");
    const list = url.endsWith("/board/notes");
    return Promise.resolve({
      status: order || list ? 200 : status,
      json: () => Promise.resolve(order ? { players: [] } : list ? notes : out),
    });
  }) as DepthWatchProps["fetch"];
  render(<DepthWatchApp serverUrl={SERVER} storage={store()} fetch={fetch} club={club} />);
}

const rows = () => [...document.querySelectorAll(".ot-dw-list li")].map((l) => l.textContent);

describe("the words", () => {
  it("says places the way they are said", () => {
    expect([1, 2, 3, 4, 11, 21].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "21st"]);
    expect(placeWords(change({}))).toBe("3rd to 1st");
    expect(placeWords(change({ before: null, after: 2 }))).toBe("New on the KC chart, 2nd.");
    expect(placeWords(change({ after: null }))).toBe("Off the KC chart, was 3rd.");
    expect(wayOf(change({}))).toBe("up");
    expect(wayOf(change({ before: 1, after: 2 }))).toBe("down");
    expect(wayOf(change({ after: null }))).toBe("down");
    expect(wayOf(change({ before: null }))).toBe("up");
  });

  it("never calls a new club a promotion", () => {
    const moved = change({ wasClub: "NYJ" });
    expect(wayOf(moved)).toBeNull();
    expect(placeWords(moved)).toBe("New club: 1st RB at KC, was with NYJ.");
  });
});

describe("depth chart watch", () => {
  it("lists changes by day with both places and since when it has watched", async () => {
    open();
    await screen.findByRole("heading", { name: "August 15, 2027" });
    screen.getByRole("heading", { name: "August 14, 2027" });
    screen.getByText(/We have been watching since August 1, 2027\./);
    expect(rows()[1]).toContain("3rd to 1st");
    expect(rows()[1]).toContain("Up");
  });

  it("asks for the days it was opened for and says so", async () => {
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(OUT) });
    }) as DepthWatchProps["fetch"];
    render(<DepthWatchApp serverUrl={SERVER} storage={store()} fetch={fetch} days={30} />);
    await screen.findByText(/These are the last 30 days\./);
    expect(asked.some((u) => u.endsWith("/depth-changes?days=30"))).toBe(true);
  });

  it("filters by position and club, and starts at the club asked for", async () => {
    open(OUT, 200, "KC");
    await screen.findByRole("heading", { name: "August 14, 2027" });
    expect(rows()).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Club"), { target: { value: "" } });
    await waitFor(() => expect(rows()).toHaveLength(2));
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "WR" } });
    await waitFor(() => expect(rows()).toHaveLength(1));
  });

  it("shows only the person's own list when asked", async () => {
    open(OUT, 200, "", [{ playerId: "sleeper:1", tag: "target", note: "" }]);
    const box = await screen.findByLabelText("Only my list");
    fireEvent.click(box);
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toContain("Ann Back");
  });

  it("says since when when nothing has moved, and what to do before the first look", async () => {
    open({ since: "2027-08-01", changes: [] });
    await screen.findByText("Nobody has moved on a depth chart yet.");
    cleanup();
    open({ since: null, changes: [] });
    await screen.findByText("We haven't looked at the list yet. Come back tomorrow.");
  });

  it("says a failure and asks for a key when the sign-in is refused", async () => {
    open({ detail: "no" }, 500);
    await screen.findByRole("button", { name: /try again/i });
    cleanup();
    const got = await askDepth(
      () => Promise.resolve({ status: 401, json: () => Promise.resolve({}) }),
      SERVER,
      "x",
    );
    expect(got.kind).toBe("needs-key");
  });

  it("treats an answer that is not a list as a problem", async () => {
    const got = await askDepth(
      () => Promise.resolve({ status: 200, json: () => Promise.resolve({ changes: 5 }) }),
      SERVER,
      "x",
    );
    expect(got.kind).toBe("problem");
  });
});
