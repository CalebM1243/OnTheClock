/** The Draft page's words for an auction league (#1631 item 2) and its ESPN paragraph (#1194). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { App, auctionKept } from "../src/dashboard/app";
import { EspnDrafts } from "../src/dashboard/espn-drafts";
import type { TextStore } from "../src/dashboard/remembered";
import { savePlatform } from "../src/league/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";

afterEach(cleanup);

const ID = "1180000000000000002";
const SNAKE = "Follow a draft from this device: who to take, and who will still be there.";
const AUCTION = "Follow an auction from this device: what to bid, and when to let go.";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function kept(auction: boolean, source = { kind: "sleeper" as const, id: ID }): Store {
  const store = new Store();
  saveSetup(store, { ...DEFAULT_SETUP, source, auction });
  return store;
}

const page = (storage: Store, leagueId: string | null = ID) =>
  render(<App serverUrl="https://draft.example" storage={storage} leagueId={leagueId} />);

describe("the line under the Draft page's title (#1631)", () => {
  it("speaks of bids for a league that drafts by auction, from the first draw", () => {
    page(kept(true));
    // No waiting, no effect: it is there in the first render.
    expect(screen.getByText(AUCTION)).toBeTruthy();
    expect(screen.queryByText(SNAKE)).toBeNull();
    expect(document.body.textContent).not.toContain("will still be there");
  });

  it("keeps today's words for a snake league", () => {
    page(kept(false));
    expect(screen.getByText(SNAKE)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/auction|bid/i);
  });

  it("keeps today's words when no league's kind is known", () => {
    page(new Store());
    expect(screen.getByText(SNAKE)).toBeTruthy();
  });

  it("keeps today's words when the saved auction settings are another league's", () => {
    page(kept(true), "1180000000000000777");
    expect(screen.getByText(SNAKE)).toBeTruthy();
  });
});

describe("auctionKept", () => {
  it("holds for a chosen ESPN league saved as an auction", () => {
    const store = kept(true, { kind: "espn", id: "44556" } as never);
    savePlatform(store, "espn");
    expect(auctionKept(store, null)).toBe(true);
  });

  it("says nothing for an ESPN save once a Sleeper league is the chosen one", () => {
    const store = kept(true, { kind: "espn", id: "44556" } as never);
    savePlatform(store, "sleeper");
    expect(auctionKept(store, ID)).toBe(false);
  });

  it("says nothing for settings typed by hand", () => {
    const store = new Store();
    saveSetup(store, { ...DEFAULT_SETUP, auction: true });
    expect(auctionKept(store, ID)).toBe(false);
  });

  it.each(["", "{", "null", "[]", '{"auction":"yes"}'])("is false for a save of %j", (raw) => {
    const store = new Store();
    store.setItem("ontheclock.setup.v1", raw);
    expect(auctionKept(store, ID)).toBe(false);
  });

  it("is false when the browser's store can't be read", () => {
    const broken: TextStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => undefined,
    };
    expect(auctionKept(broken, ID)).toBe(false);
  });
});

describe("the ESPN paragraph on the Draft page (#1194)", () => {
  const show = () =>
    render(
      <EspnDrafts
        serverUrl="https://draft.example"
        token=""
        ready
        read={() => Promise.resolve(new Response(JSON.stringify({ feeds: [] })))}
        onFollow={() => undefined}
      />,
    );

  it("asks first whether the reader is in an ESPN league, in one sentence with the link", async () => {
    show();
    const link = await screen.findByRole("link", { name: "Get the extension" });
    const said = link.closest("p")?.textContent?.replace(/\s+/g, " ").trim();
    expect(said).toBe(
      "In an ESPN league? Your draft shows up here once our Chrome extension is on your computer. Get the extension",
    );
    expect(link.getAttribute("href")).toBe("/app/extension/");
  });
});
