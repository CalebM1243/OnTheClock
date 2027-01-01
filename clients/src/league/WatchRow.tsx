/**
 * "Your Sunday: what to watch now" on This week (issue #3174): the way to the page that says
 * which game to turn on, on a day whose NFL games aren't all over. It comes after the card
 * above it is drawn, and never in the sample league.
 */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { NflGameOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { OnlyPages } from "./limit";
import type { LeagueFetch } from "./load";
import { loadNflGames } from "./nfl-load";

const ENDED = new Set(["over", "canceled", "postponed"]);

/** Whether a game of the reader's own day is on or still to come. */
export function gamesToday(games: readonly NflGameOut[], now: number): boolean {
  const today = new Date(now).toDateString();
  return games.some(
    (game) =>
      !ENDED.has(game.state) &&
      game.kickoff !== null &&
      new Date(game.kickoff).toDateString() === today,
  );
}

/** The row, or `null`. A hook of the page's own, so that the games are asked for along with
 * its other answers and not after the first of them is drawn. */
export function useWatchRow(props: {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly now: () => number;
}): JSX.Element | null {
  const { fetch, serverUrl, token, now } = props;
  // Asked for with the page's other answers, and again by a page left open for long.
  const half = Math.floor(now() / 1_800_000);
  const whole = useContext(OnlyPages) === null;
  const [games, setGames] = useState<readonly NflGameOut[]>([]);
  useEffect(() => {
    if (!whole) return undefined;
    let wanted = true;
    void loadNflGames(fetch, serverUrl, token).then((answer) => {
      if (wanted && answer.kind === "ok") setGames(answer.games.games);
    });
    return () => {
      wanted = false;
    };
  }, [whole, serverUrl, token, half]);
  if (!gamesToday(games, now())) return null;
  const day = new Date(now()).toLocaleDateString("en-US", { weekday: "long" });
  return (
    <div class="ots-card otl-sundaycard">
      <a class="otl-sundayrow" href="/app/sunday-plan/">
        Your {day}: what to watch now
        <Icon name="chevron-right" />
      </a>
    </div>
  );
}
