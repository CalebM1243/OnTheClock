/** A player tapped on a page outside League opens in the person's ESPN league: the page's ids
 * are Sleeper's, unless the player says which league's number he has. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import { PlayerOpener, TapName, type TapPlayer } from "../src/player/Tap";

afterEach(cleanup);

const SRC = join(import.meta.dirname, "../src");
const KEPT: Readonly<Record<string, string>> = {
  "ontheclock.league.espn.v1": "4242",
  "ontheclock.league.platform.v1": "espn",
};
const storage = { getItem: (key: string) => KEPT[key] ?? null, setItem: () => undefined };

async function asks(player: TapPlayer): Promise<string | undefined> {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    return Promise.resolve(new Response(JSON.stringify({ detail: "None" }), { status: 404 }));
  };
  render(
    <PlayerOpener platform="sleeper" {...{ storage, fetch }} serverUrl="" token="k" chosen noPeek>
      <TapName player={player} />
    </PlayerOpener>,
  );
  fireEvent.click(screen.getByRole("button", { name: player.name }));
  await waitFor(() => expect(asked.some((url) => url.includes("/players/"))).toBe(true), {
    timeout: 5000,
  });
  return asked.find((url) => url.includes("/players/"));
}

const man = { name: "Al Runner", position: "RB", team: "SEA" };

describe("a player tapped with an ESPN league chosen", () => {
  it("is matched from Sleeper's id", async () => {
    expect(await asks({ ...man, playerId: "9226" })).toBe(
      "/api/v1/espn/leagues/4242/players/9226?from=sleeper",
    );
  });

  it("is asked for by ESPN's number where he comes from that league", async () => {
    const at = { platform: "espn", leagueId: "4242", username: "" } as const;
    expect(await asks({ ...man, playerId: "4431566", at })).toBe(
      "/api/v1/espn/leagues/4242/players/4431566",
    );
  });
});

/** Pages whose players each carry their own league, or say the id is Sleeper's. */
const SAY_THEMSELVES = [
  "league/YourPlayers.tsx",
  "monday/MondayApp.tsx",
  "sundayplan/SundayPlanApp.tsx",
];

describe("every page of Sleeper ids", () => {
  it("asks the chosen league, whichever site it is on", () => {
    const wrong = readdirSync(SRC, { recursive: true, encoding: "utf8" })
      .map((file) => file.replaceAll("\\", "/"))
      .filter((file) => file.endsWith(".tsx") && !SAY_THEMSELVES.includes(file))
      .filter((file) =>
        [...readFileSync(join(SRC, file), "utf8").matchAll(/<PlayerOpener([^>]*)>/g)].some(
          ([, props = ""]) =>
            props.includes('platform="sleeper"') &&
            props.includes("storage") &&
            !/\bchosen\b/.test(props),
        ),
      );
    expect(wrong).toEqual([]);
  });
});
