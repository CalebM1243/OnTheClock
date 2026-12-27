/**
 * "Best free players" on Waivers: the league's free players to browse, a few of each
 * position or the best of one, each with his points this week and what adding him would do
 * for the person's team (the Waivers page's own gain and drop, from `/free`). It is read
 * once the card comes into view, and again for each position asked for. Under a player
 * someone would have to go for, "Drop someone else" prices every other drop.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { FreePlayerOut, FreePlayersAnswer } from "../core/api.gen";
import { ProblemRow } from "../site/Problem";
import { about, asShown, shownPoints } from "./counted";
import { DropChoices } from "./DropChoices";
import type { Asking } from "./find-player";
import { loadFree, type FreePosition, type FreeRead } from "./free-load";
import { howToAdd } from "./move-row";
import { Half, PlayerRow, type RowTag } from "./PlayerRow";
import { ShowAll } from "./ShowAll";
import { nextWeeks } from "./weeks";

/** The tabs in their order; the server says which have anyone free. */
const TABS: readonly FreePosition[] = ["QB", "RB", "WR", "TE", "K", "DEF"];
const ALL = "All";

/** How many of one position stand there before "Show all". */
const FIRST = 8;

/** A gain under this prints as 0.0: he would not help. */
const HELPS = 0.05;

/** What adding him does for the team, in the trending list's words. "" when it does nothing. */
export function freeWorth(row: FreePlayerOut, weeks: number): string {
  if (row.gain === null || row.gain < HELPS) return "";
  const room =
    row.drop !== null
      ? `, dropping ${row.drop.name}`
      : row.toIr !== null
        ? `, moving ${row.toIr.name} to IR`
        : "";
  const points = `+${row.gain.toFixed(1)} pts for you`;
  if (row.clearsFloor !== false) return `${points}${room}`;
  const when = weeks <= 1 ? "this week" : `over the ${nextWeeks(weeks)}`;
  return `${points} ${when}${room}. Not worth a claim yet`;
}

/** The line over the list: what its order means, or that nobody listed would help. */
export function freeLead(answer: FreePlayersAnswer): string {
  if (answer.players.length === 0) {
    return answer.position === null
      ? "Nobody we have numbers for is free in your league."
      : "Nobody free at this position.";
  }
  const helps = answer.players.some((row) => row.gain !== null && row.gain >= HELPS);
  return helps
    ? "Those who would help your team most come first."
    : "None of these would improve your lineup. They are in order of expected points.";
}

function tagsOf(row: FreePlayerOut, suggested: boolean): RowTag[] {
  if (suggested) return [{ short: "Suggested above" }];
  const helps = row.gain !== null && row.gain >= HELPS && row.clearsFloor !== false;
  return helps ? howToAdd(row.addable, row.player.name) : [];
}

function Row(props: {
  readonly row: FreePlayerOut;
  readonly weeks: number;
  readonly suggested: boolean;
  readonly asking: Asking;
}): JSX.Element {
  const { row } = props;
  const player = asShown(row.player);
  // Someone has to go and the pickup helps: the person may rather drop another player.
  const choose = row.drop !== null && row.gain !== null && row.gain >= HELPS;
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={<Half player={row.player} text={row.player.name} note={about(player)} />}
        tags={tagsOf(row, props.suggested)}
        by={[props.suggested ? "" : freeWorth(row, props.weeks)]}
        points={shownPoints(player).toFixed(1)}
        span="pts this week"
      />
      {choose && <DropChoices {...props.asking} add={row.player} />}
    </li>
  );
}

/** Whether the card has come near the screen: until then nothing is asked for. A browser
 * without the observer asks at once. */
function useSeen(card: { readonly current: HTMLElement | null }): boolean {
  const [seen, setSeen] = useState(typeof IntersectionObserver !== "function");
  useEffect(() => {
    const element = card.current;
    if (seen || element === null) return;
    const watch = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setSeen(true);
      },
      { rootMargin: "300px" },
    );
    watch.observe(element);
    return () => watch.disconnect();
  }, [seen, card]);
  return seen;
}

/** Each position's answer, read once per position and kept while the card stands. */
function useFree(asking: Asking, position: FreePosition | null, seen: boolean) {
  const [reads, setReads] = useState<ReadonlyMap<string, FreeRead>>(new Map());
  const [attempt, setAttempt] = useState(0);
  const key = position ?? ALL;
  const asked = useRef(new Set<string>());
  useEffect(() => {
    if (!seen || asked.current.has(key)) return;
    asked.current.add(key);
    let live = true;
    void loadFree(asking, position).then((read) => {
      if (live) setReads((before) => new Map(before).set(key, read));
      else asked.current.delete(key);
    });
    return () => {
      live = false;
    };
    // The league is the card's `key`: another league is another card.
  }, [seen, key, attempt]);
  const again = (): void => {
    asked.current.delete(key);
    setReads((before) => {
      const next = new Map(before);
      next.delete(key);
      return next;
    });
    setAttempt((n) => n + 1);
  };
  return { read: reads.get(key) ?? null, first: reads.get(ALL) ?? null, again };
}

/** The positions to offer: all six until the first answer says which have anyone free. */
function tabsOf(first: FreeRead | null): readonly FreePosition[] {
  if (first?.kind !== "ok") return TABS;
  const free = new Set(first.answer.positions);
  return TABS.filter((tab) => free.has(tab));
}

/** Give it the league as its `key`: another league starts again. */
export function FreePlayers(
  props: Asking & {
    /** The players a move or a defense card above already suggests. */
    readonly suggested?: ReadonlySet<string>;
  },
): JSX.Element {
  const card = useRef<HTMLElement>(null);
  const seen = useSeen(card);
  const [position, setPosition] = useState<FreePosition | null>(null);
  const { read, first, again } = useFree(props, position, seen);
  const tabs: readonly (FreePosition | null)[] = [null, ...tabsOf(first)];
  return (
    <section ref={card} class="ots-card otl-free" aria-labelledby="otl-free-title">
      <h2 id="otl-free-title">Best free players</h2>
      <div class="otl-free-tabs" role="group" aria-label="Position" data-noswipe>
        {tabs.map((tab) => (
          <button
            key={tab ?? ALL}
            type="button"
            aria-pressed={tab === position}
            onClick={() => setPosition(tab)}
          >
            {tab ?? ALL}
          </button>
        ))}
      </div>
      <div aria-live="polite" aria-busy={read === null}>
        {read === null && <p class="otl-free-wait">Reading the free players…</p>}
        {read?.kind === "failed" && (
          <ProblemRow part="The free players" message={read.message} onRetry={again} />
        )}
        {read?.kind === "ok" && (
          <>
            <p class="otl-free-lead">{freeLead(read.answer)}</p>
            {read.answer.players.length > 0 && (
              // One position is a long list: its first rows, then the rest on request.
              <ShowAll
                key={position ?? ALL}
                items={read.answer.players}
                what="players"
                first={position === null ? read.answer.players.length : FIRST}
              >
                {(shown) => (
                  <ol class="otl-jobs">
                    {shown.map((row) => (
                      <Row
                        key={row.player.playerId}
                        row={row}
                        weeks={read.answer.weeks}
                        asking={props}
                        suggested={props.suggested?.has(row.player.playerId) === true}
                      />
                    ))}
                  </ol>
                )}
              </ShowAll>
            )}
          </>
        )}
      </div>
    </section>
  );
}
