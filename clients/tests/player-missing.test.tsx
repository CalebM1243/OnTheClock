/** The player view when its script doesn't come, and where Safari differs. */
import { readdirSync, readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PlayerOpener, Tap } from "../src/player/Tap";

vi.mock("../src/player/PlayerSheet", () => {
  throw new Error("the script is gone");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function tapped(fetched: () => Promise<Response>): void {
  vi.stubGlobal("fetch", vi.fn(fetched));
  render(
    <PlayerOpener platform="sleeper">
      <div class="ot-taps">
        <Tap
          player={{
            playerId: "77",
            name: "Ann Runner",
            position: "RB",
            team: "DET",
            facts: { tiles: [] },
          }}
        />
      </div>
    </PlayerOpener>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Ann Runner, player details" }));
}

describe("a view that doesn't load", () => {
  it("blames the internet when nothing answers, and can be closed", async () => {
    tapped(() => Promise.reject(new Error("offline")));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Check your internet");
    expect(screen.queryByRole("button", { name: "Reload" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("offers a reload when the page still comes: the app was updated", async () => {
    tapped(() => Promise.resolve(new Response("", { status: 200 })));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Handcuff was updated");
    expect(screen.getByRole("button", { name: "Reload" })).toBeTruthy();
  });

  it("calls a page the server can't give a lost connection", async () => {
    tapped(() => Promise.resolve(new Response("", { status: 503 })));
    expect((await screen.findByRole("alert")).textContent).toContain("Check your internet");
  });
});

it("no table row is a touch area: older Safari takes no position on one, so it covers the page", () => {
  const files = readdirSync("src", { recursive: true, encoding: "utf8" }).filter((f) =>
    f.endsWith(".tsx"),
  );
  expect(files.length).toBeGreaterThan(50);
  for (const file of files)
    expect(readFileSync(`src/${file}`, "utf8"), file).not.toMatch(/<tr\b[^>]*ot-taps/);
});
