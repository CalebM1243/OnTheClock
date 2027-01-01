/** Where the keyboard goes when a press takes its own button away (With and without). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { WithWithoutApp } from "../src/with-without/WithWithoutApp";

afterEach(cleanup);

const man = (playerId: string, name: string) => ({
  playerId,
  espnId: null,
  name,
  position: "WR",
  team: "KC",
});
const average = { games: 2, points: 10, targets: 5, carries: 0 };
const ROW = {
  player: man("1", "Made Up"),
  teammate: { player: man("2", "Other One"), withHim: average, withoutHim: average },
};

describe("Every game", () => {
  it("takes the keyboard to the top with the player it opens", async () => {
    const kept = JSON.stringify({ token: "made-up" });
    render(
      <WithWithoutApp
        serverUrl="https://example.test"
        storage={{ getItem: () => kept, setItem: () => undefined }}
        search=""
        onAddress={() => undefined}
        fetch={() =>
          Promise.resolve({
            status: 200,
            json: () => Promise.resolve({ season: 2027, closed: null, rows: [ROW] }),
          })
        }
      />,
    );
    const button = await screen.findByRole("button", { name: "Every game of Made Up" });
    button.focus();
    fireEvent.click(button);
    await waitFor(() => expect(document.activeElement?.tagName).toBe("H1"));
  });
});
