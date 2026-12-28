import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Scoreboard, Strategies } from "../src/core/api.gen";
import { GuillotinePage } from "../src/guillotine/GuillotinePage";
import { StatsPage } from "../src/stats/StatsPage";
import { StrategiesPage } from "../src/strategies/StrategiesPage";

/** Words of our test notes, which a stranger reading the small print can't follow. */
const OURS =
  /\bseats?\b|\bwire\b|bootstrap|\btune\b|test part|PR \d|Issue #|\bCI\b|\bCPU\b|Brier|log-loss/i;

function served(name: string): unknown {
  const path = join(import.meta.dirname, "../../backend/src/ontheclock/showcase", name);
  return JSON.parse(readFileSync(path, "utf-8"));
}

/** Everything a person can read, folds and tooltips included. */
function words(page: Element): string {
  const said = [...page.querySelectorAll("[aria-label], [title]")].map(
    (e) => `${e.getAttribute("aria-label") ?? ""} ${e.getAttribute("title") ?? ""}`,
  );
  return [page.textContent, ...said].join(" ");
}

afterEach(cleanup);

describe("the small print is in the reader's words (#1559)", () => {
  it.each([
    ["Stats", <StatsPage board={served("scoreboard.json") as Scoreboard} />],
    ["Strategies", <StrategiesPage page={served("strategies.json") as Strategies} />],
    ["the survival calculator", <GuillotinePage />],
  ])("on %s", (_name, page) => {
    const text = words(render(page).container);
    expect(text.length).toBeGreaterThan(500);
    expect(
      OURS.exec(text)?.input.slice(
        Math.max(0, OURS.exec(text)!.index - 80),
        OURS.exec(text)!.index + 80,
      ),
    ).toBeUndefined();
  });
});
