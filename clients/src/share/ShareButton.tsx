/**
 * The Share buttons on the League pages (issue #1179): the sheet, the cards and the drawing
 * are one extra script, fetched at the first press (OpenShare.tsx).
 */
import type { JSX } from "preact";

import type { PlayoffOdds, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { rivals, type VersusRow } from "../league/rivalry";
import { ShareButton } from "./OpenShare";

export function ShareRivalry(props: {
  readonly data: RivalriesOut;
  readonly team: number;
  readonly rows: readonly VersusRow[];
  readonly storage: TextStore;
  /** The rival the sheet starts on (the one opened on the page). */
  readonly against?: number;
  readonly label?: string;
}): JSX.Element | null {
  if (rivals(props.rows).length === 0) return null;
  const { label, ...sheet } = props;
  return (
    <ShareButton
      load={() => import("./sheets").then((m) => m.RivalrySheet)}
      sheet={sheet}
      {...(label === undefined ? {} : { label })}
    />
  );
}

/** Whether there is a chance worth sharing: `team` is still in it and its chance does not
 * round to 0. The same rule as `titleData` (title-card.ts), kept here so the page does
 * not load the cards to decide whether to show the button. */
export function hasChance(odds: PlayoffOdds, team: number): boolean {
  if (odds.bracket) {
    const own = odds.bracket.teams.find((t) => t.team === team);
    if (own === undefined || own.state === "out") return false;
    return own.state === "champion" || Math.round(own.title * 100) > 0;
  }
  const now = odds.teams.find((t) => t.team === team)?.playoffs.at(-1);
  return odds.inSeason && odds.weeks.length > 0 && now !== undefined && Math.round(now * 100) > 0;
}

export function ShareChance(props: {
  readonly odds: PlayoffOdds;
  readonly team: number | null;
}): JSX.Element | null {
  const { odds, team } = props;
  if (team === null || !hasChance(odds, team)) return null;
  return (
    <ShareButton
      load={() => import("./sheets").then((m) => m.ChanceSheet)}
      sheet={{ odds, team }}
    />
  );
}

export { ShareButton };
