/** The names a new draft starts with: the order just drawn, or the league's, asked before
 * they replace names already there. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { type Door, FillFromLeague } from "../site/FillFromLeague";
import type { OwnLeague } from "../site/league-names";
import { drawnOrder, type LeagueRules, leagueRules } from "./from-elsewhere";

interface Found {
  readonly names: readonly string[];
  readonly league: OwnLeague;
}

export interface Filled {
  readonly names: string;
  readonly rules: LeagueRules | null;
}

/** A line about what was filled in. */
function said(league: OwnLeague, rules: LeagueRules | null): string {
  const order =
    league.kind === "espn" ? "Check the order: ESPN lists teams in its own, not the draft's." : "";
  const left =
    rules !== null && rules.leftOut.length > 0
      ? `This page has no spot for ${rules.leftOut.join(", ")}; the rounds still count it.`
      : "";
  const auction = rules?.auction === true ? "Your league drafts by auction, which isn't here." : "";
  return [order, left, auction].filter((line) => line !== "").join(" ");
}

export function drawnNote(at: number): string {
  const time = new Date(at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `In the order you drew at ${time}.`;
}

/** The drawn order a new draft starts from, or null. */
export function useDrawn(storage: TextStore, now: () => number): ReturnType<typeof drawnOrder> {
  return useState(() => drawnOrder(storage, now()))[0];
}

export function FillIn(
  props: Door & {
    /** Names are in the box that the person didn't get from this button. */
    readonly guard: boolean;
    readonly onFill: (filled: Filled, note: string) => void;
  },
): JSX.Element {
  const [asking, setAsking] = useState<Found | null>(null);
  const use = ({ names, league }: Found): void => {
    const rules = leagueRules(props.storage);
    setAsking(null);
    props.onFill({ names: names.join("\n"), rules }, said(league, rules));
  };
  return (
    <>
      <div class="oth-row">
        <FillFromLeague
          {...props}
          onNames={(names, league) =>
            props.guard ? setAsking({ names, league }) : use({ names, league })
          }
        />
      </div>
      {asking !== null && (
        <div class="oth-row" role="group" aria-label="Replace the names?">
          <span role="status">Replace the names?</span>
          <button type="button" class="ot-btn" onClick={() => use(asking)}>
            Replace
          </button>
          <button type="button" class="ot-btn" data-kind="quiet" onClick={() => setAsking(null)}>
            Keep mine
          </button>
        </div>
      )}
    </>
  );
}
