/** The snake-only pages say so to an auction league (#3003). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { AuctionLine } from "../src/site/AuctionLine";
import { DEFAULT_SETUP, SETUP_KEY } from "../src/site/league-setup";

afterEach(cleanup);

const store = (kept: string | null) => ({
  getItem: (key: string) => (key === SETUP_KEY ? kept : null),
  setItem: () => undefined,
});

describe("the line on a snake-draft page", () => {
  it("stands for a saved auction league", () => {
    render(<AuctionLine storage={store(JSON.stringify({ ...DEFAULT_SETUP, auction: true }))} />);
    expect(screen.getByRole("link").getAttribute("href")).toBe("/app/board/");
    expect(document.body.textContent).toContain("Your league drafts by auction");
  });

  it.each([null, "{", "null", JSON.stringify(DEFAULT_SETUP)])("is not there for %s", (kept) => {
    render(<AuctionLine storage={store(kept)} />);
    expect(document.body.textContent).toBe("");
  });
});
