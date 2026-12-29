/**
 * The mark after a player's opponent (Meets.tsx): how much that defense has given up to his
 * position, as "What defenses give up" has it. Fetched with `import()` after the rows are drawn.
 */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { AllowedOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { loadAllowed } from "./allowed-load";
import { Around, type Defenses, type MeetsLeague } from "./Meets";

/** The positions a defense has a place against; no mark for a kicker or a defense. */
const PLACED = new Set(["QB", "RB", "WR", "TE"]);
/** Before this week the figures rest on too little. */
const FIRST_WEEK = 4;
/** This many at each end are shaded. */
const ENDS = 10;

export interface Mark {
  readonly shade: "most" | "fewest" | "plain";
  readonly short: string;
  readonly said: string;
}

const NAMES: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "wide receivers",
  TE: "tight ends",
};

/** Whether the answer speaks of the week the rows show, and says enough to mark them. */
const current = (found: AllowedOut | null, week: number): found is AllowedOut =>
  found !== null && !found.unread && !found.early && week >= FIRST_WEEK && found.week === week;

/** How `opponent` stands against `position` in `week`; `null` where the answer can't say.
 * Place 1 gives up the most points. */
export function markOf(
  found: AllowedOut | null,
  week: number,
  position: string | null | undefined,
  opponent: string,
): Mark | null {
  if (!current(found, week) || !position || !PLACED.has(position)) return null;
  const defenses = found.positions.find((p) => p.position === position)?.defenses ?? [];
  const row = defenses.find((defense) => defense.team === opponent);
  if (row === undefined) return null;
  const fromFewest = defenses.length - row.place + 1;
  const shade = row.place <= ENDS ? "most" : fromFewest <= ENDS ? "fewest" : "plain";
  const short = ordinal(shade === "fewest" ? fromFewest : row.place);
  const rank = shade === "fewest" ? fromFewest : row.place;
  const end = shade === "fewest" ? "fewest" : "most";
  const said = `gives up the ${rank === 1 ? "" : `${short} `}${end} points to ${NAMES[position]}`;
  return { shade, short, said };
}

/** Each league's answer, asked once a visit. A read that failed is asked again. */
const asked = new Map<string, Promise<AllowedOut | null>>();

export function forgetDefenses(): void {
  asked.clear();
}

function defensesOf(league: MeetsLeague): Promise<AllowedOut | null> {
  const { fetch, serverUrl, token, platform, leagueId } = league;
  const key = `${serverUrl}|${platform}|${leagueId}`;
  let read = asked.get(key);
  if (read === undefined) {
    read = loadAllowed(fetch, serverUrl, token, platform, leagueId).then((loaded) => {
      if (loaded.kind === "ok") return loaded.found;
      asked.delete(key);
      return null;
    });
    asked.set(key, read);
  }
  return read;
}

/** The league's answer, asked for by the first row that can use it, after it is drawn: the
 * row stands without it. */
function useDefenses(around: Defenses | null, position: string): AllowedOut | null {
  const [found, setFound] = useState<AllowedOut | null>(null);
  const league = around?.league;
  const wanted =
    around !== null &&
    around.week >= FIRST_WEEK &&
    around.league.platform !== "yahoo" &&
    PLACED.has(position);
  useEffect(() => {
    if (!wanted || league === undefined) return;
    let live = true;
    void defensesOf(league).then((answer) => {
      if (live) setFound(answer);
    });
    return () => {
      live = false;
    };
  }, [wanted, league?.serverUrl, league?.platform, league?.leagueId, around?.week]);
  return found;
}

const ARROWS = { most: "▲", fewest: "▼", plain: "" } as const;

export default function Defense(props: {
  readonly position: string | null | undefined;
  readonly opponent: string;
}): JSX.Element | null {
  const around = useContext(Around);
  const found = useDefenses(around, props.position ?? "");
  if (around === null) return null;
  const mark = markOf(found, around.week, props.position, props.opponent);
  if (mark === null) return null;
  const inside = (
    <>
      <span aria-hidden="true">
        {ARROWS[mark.shade]}
        {mark.short}
      </span>
      <span class="ot-sr">
        {props.opponent} {mark.said}
      </span>
    </>
  );
  const { open } = around;
  if (open === undefined) {
    return (
      <span class="otm-mark" data-shade={mark.shade}>
        {inside}
      </span>
    );
  }
  return (
    <button
      type="button"
      class="otm-mark"
      data-shade={mark.shade}
      onClick={() => open(props.position ?? "")}
    >
      {inside}
    </button>
  );
}
