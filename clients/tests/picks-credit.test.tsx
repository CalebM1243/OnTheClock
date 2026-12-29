/** The credit on pages that show Fantasy Football Calculator's average picks (#2918). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { PicksCredit, PICKS_URL } from "../src/site/PicksCredit";

afterEach(cleanup);

describe("the average picks' credit", () => {
  it("names the list and links to it", () => {
    render(<PicksCredit from="ffc" />);
    const link = screen.getByRole("link", { name: "Fantasy Football Calculator" });
    expect(link.getAttribute("href")).toBe(PICKS_URL);
  });

  it.each(["sleeper", undefined] as const)("says nothing for %s", (from) => {
    const { container } = render(<PicksCredit from={from} />);
    expect(container.textContent).toBe("");
  });
});
