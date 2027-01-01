// The Board's tabs have addresses, and the links under it follow the season.
import { act, cleanup, renderHook } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { useView, viewAt } from "../src/board/use-view";

afterEach(cleanup);

describe("an address for each tab", () => {
  it.each([
    ["", "tiers"],
    ["#tiers", "tiers"],
    ["#bargains", "gaps"],
    ["#movers", "movers"],
    ["#my-notes", "notes"],
    ["#my-list", "notes"],
    ["#my-plan", "plan"],
    ["#nothing-here", "tiers"],
  ])("%j opens %s", (hash, view) => {
    expect(viewAt(hash)).toBe(view);
  });

  it("writes the address on a change of tab and follows it back", () => {
    const { result } = renderHook(() => useView());
    expect(result.current[0]).toBe("tiers");
    void act(() => result.current[1]("movers"));
    expect([result.current[0], location.hash]).toEqual(["movers", "#movers"]);
    void act(() => {
      history.replaceState(null, "", "#my-list");
      dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(result.current[0]).toBe("notes");
    // Pressing the tab that is shown leaves the address as it was.
    void act(() => result.current[1]("notes"));
    expect(location.hash).toBe("#my-list");
  });
});
