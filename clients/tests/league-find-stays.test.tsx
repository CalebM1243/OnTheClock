/** A player picked in site search: the League page's scroll to the new tab's top gives way,
 * so the look-up card can bring its answer onto the screen. */
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { takeFindWish } from "../src/league/find-wish";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import type { TabHistory } from "../src/league/tab-history";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const fetch: LeagueFetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve([]) });

afterEach(() => {
  cleanup();
  takeFindWish();
  vi.unstubAllGlobals();
});

describe("a name from site search", () => {
  it("is not fought by the tab's scroll to its top", () => {
    let watching = 0;
    vi.stubGlobal("fetch", () => Promise.resolve(new Response("[]")));
    vi.stubGlobal("scrollTo", () => undefined);
    vi.stubGlobal("requestAnimationFrame", (draw: () => void) => {
      draw();
      return 0;
    });
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe(): void {
          watching += 1;
        }
        disconnect(): void {
          watching -= 1;
        }
      },
    );
    let goTo: (tab: string | null) => void = () => undefined;
    let tap: (hash: string) => void = () => undefined;
    const tabHistory: TabHistory = {
      current: () => "lineup",
      push: () => undefined,
      replace: () => undefined,
      listen: (onChange) => {
        goTo = onChange;
        return () => undefined;
      },
    };
    const store = new Store();
    saveChoice(store, { leagueId: "1180000000000000001", username: "me" });
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => 0}
        tabHistory={tabHistory}
        links={(open) => {
          tap = open;
          return () => undefined;
        }}
      />,
    );
    const before = watching;
    // What a changed address does: the history is heard first, then the link.
    void act(() => goTo(null));
    expect(watching).toBe(before + 1);
    void act(() => tap("#player/allen"));
    expect(watching).toBe(before);
  });
});
