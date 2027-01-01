/** "News: Walker III +1", folded beside Find on the card's top row, for the players the
 * person is choosing between (#3267). It takes no line of its own, so the other options stay
 * in sight and nothing under a finger moves. Shown only, never counted: a headline changes no
 * advice, order or number, and nothing here says what a story means. With headlines off,
 * failing or slow there is nothing and nothing waits.
 *
 * Asked once when the person is three picks away and once when their turn starts, if the
 * names changed, and never more than once in 30 seconds. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { HeadlineOut, HeadlinesOut } from "../core/api.gen";
import type { DraftState } from "../core/state";
import { surname, type AdviceView, type OptionRow } from "../core/view";
import type { LeagueFetch } from "../league/load";
import { loadHeadlines, silentWords } from "../today/headlines";
import { FoundBy, Headline, HEADLINE_CSS } from "../ui/Headline";
import { InjuryTag } from "../ui/InjuryTag";
import type { TurnNewsSlotValue } from "../ui/turn-news-slot";

const NEAR_PICKS = 3;
const OTHERS_SHOWN = 5;
/** Asked about more than are shown, so a pick's final order rarely needs a second question. */
const ASKED = 12;
const EACH = 2;
const APART_MS = 30_000;
const FRESH_MS = 48 * 3_600_000;

const CSS = `${HEADLINE_CSS}
/* Its button stands in the card's top row; opened, the stories take a row under it. */
.otd-news { display: contents; }
.otc-card-top:has(.otd-news) > .otc-card-end { margin-left: 0; }
/* A phone's plan card has no room for both; its last line says the order may still change. */
@media (max-width: 600px) { .otc-card-top:has(.otd-news) .otc-card-role { display: none; } }
@media (max-width: 360px) { .otd-news-chip { max-width: 8em; } }
.otd-news-chip { min-width: 0; max-width: 11em; height: 28px; margin-left: auto; padding: 0 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 1px solid var(--field); border-radius: var(--ot-radius-md); background: none; color: var(--text); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otd-news-chip[aria-expanded="true"] { background: var(--text); color: var(--bg); }
.otd-news-chip:focus-visible { outline: 2px solid var(--link); outline-offset: 1px; }
.otd-news-open { order: 1; flex-basis: 100%; min-width: 0; padding: 4px 12px 8px; border-radius: var(--ot-radius-lg); background: var(--raised); font-size: var(--ot-text-sm); }
.otd-news-open ul { margin: 0; padding: 0; list-style: none; }
.otd-news-open li { display: flex; flex-direction: column; gap: 4px; padding: 6px 0; border-bottom: 1px solid color-mix(in srgb, var(--text) 12%, transparent); }
.otd-news-open li > b { display: flex; align-items: center; gap: 6px; }
.otd-news-open p { margin: 6px 0 0; color: var(--soft); }
`;

/** What the page asks with. */
export interface TurnNewsFrom {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: LeagueFetch;
  readonly store: { readonly state: DraftState };
  readonly slot: number | null;
}

interface Turn {
  /** The person's next pick, which names the turn an answer belongs to. */
  readonly pickNo: number;
  readonly mine: boolean;
}

/** What is kept for a draft, through a change of tab. */
interface Kept {
  askedAt?: number;
  /** The turn's part already dealt with, and what was asked for it. */
  done?: string;
  asked?: string;
  got?: { readonly pickNo: number; readonly read: HeadlinesOut };
  off?: boolean;
}

const KEPT = new WeakMap<TurnNewsFrom["store"], Kept>();

function keptFor(store: TurnNewsFrom["store"]): Kept {
  const kept = KEPT.get(store) ?? {};
  KEPT.set(store, kept);
  return kept;
}

/** The person's turn, now or at most three picks away; else null. */
function nearTurn(state: DraftState, slot: number | null, mine: boolean): Turn | null {
  const snapshot = state.live?.snapshot;
  if (snapshot === undefined || slot === null) return null;
  const manager = snapshot.context.slotToManagerId?.[slot];
  const turn = snapshot.turns.find((one) => one.managerId === manager);
  if (turn === undefined || turn.nextPickNo === null) return null;
  if (!mine && !(turn.picksBefore !== null && turn.picksBefore <= NEAR_PICKS)) return null;
  return { pickNo: turn.nextPickNo, mine };
}

const bare = (playerId: string): string => playerId.replace(/^sleeper:/, "");

/** The players of the toss-up and the first other options, in the advice's order. */
export function wanted(advice: AdviceView, others = OTHERS_SHOWN): readonly OptionRow[] {
  const toss = new Set(advice.best === null ? [] : [advice.best.playerId, ...advice.best.level]);
  let left = others;
  return advice.listed.filter((row) => toss.has(row.playerId) || left-- > 0);
}

/** "News: Walker III +1". */
export function chipWords(names: readonly string[]): string {
  const more = names.length - 1;
  return more > 0 ? `News: ${names[0]} +${more}` : `News: ${names[0]}`;
}

export interface Told {
  readonly row: OptionRow;
  readonly headlines: readonly HeadlineOut[];
}

/** Who of them was written about in the last 48 hours, with at most two stories each. */
export function toldOf(
  rows: readonly OptionRow[],
  headlines: readonly HeadlineOut[],
  now: number,
): readonly Told[] {
  const fresh = headlines.filter((h) => now - Date.parse(h.time) <= FRESH_MS);
  return rows.flatMap((row) => {
    const id = bare(row.playerId);
    const his = fresh.filter((h) => h.players.some((p) => p.playerId === id)).slice(0, EACH);
    return his.length === 0 ? [] : [{ row, headlines: his }];
  });
}

/** Asks when the turn calls for it; the answer is kept with the turn it was asked for. */
function useAsk(from: TurnNewsFrom, turn: Turn | null, advice: AdviceView): Kept {
  const kept = keptFor(from.store);
  const [, drawAgain] = useState(0);
  useEffect(() => {
    if (turn === null || kept.off || advice.status !== "ready") return;
    const part = `${turn.pickNo}:${turn.mine ? "mine" : "near"}`;
    if (kept.done === part) return;
    // Only Sleeper's ids: a player known by ESPN's number alone is in no headline.
    const ids = advice.listed
      .slice(0, ASKED)
      .map((row) => bare(row.playerId))
      .filter((id) => !id.includes(":"));
    const names = `${turn.pickNo}:${[...ids].sort().join(",")}`;
    const now = Date.now();
    if (ids.length === 0) return;
    if (kept.asked === names) return void (kept.done = part);
    // Too soon: the panel draws again each second, and asks then.
    if (kept.askedAt !== undefined && now - kept.askedAt < APART_MS) return;
    Object.assign(kept, { done: part, asked: names, askedAt: now });
    void loadHeadlines(from.fetch, from.serverUrl, from.token, { players: ids, days: 2 }).then(
      (read) => {
        if (read === "off") kept.off = true;
        // An answer for a turn that is over is thrown away.
        if (read === null || read === "off" || kept.asked !== names) return;
        kept.got = { pickNo: turn.pickNo, read };
        drawAgain((n) => n + 1);
      },
    );
  });
  return kept;
}

function Opened(props: {
  readonly told: readonly Told[];
  readonly lastRead: string | null;
  readonly now: number;
}): JSX.Element {
  const silent = silentWords(props.lastRead, props.now);
  return (
    <div class="otd-news-open" role="group" aria-label="News today">
      <ul>
        {props.told.map(({ row, headlines }) => (
          <li key={row.playerId}>
            <b>
              {row.name}
              <InjuryTag injury={row.injury} />
            </b>
            {headlines.map((headline) => (
              <Headline key={headline.url} headline={headline} now={props.now} />
            ))}
          </li>
        ))}
      </ul>
      {silent === null ? null : <p>{silent}</p>}
      <p>
        <FoundBy />
      </p>
    </div>
  );
}

export function TurnNews(props: {
  readonly from: TurnNewsFrom;
  readonly advice: AdviceView;
  readonly mine: boolean;
}): JSX.Element | null {
  const { from, advice } = props;
  const turn = nearTurn(from.store.state, from.slot, props.mine);
  const { got } = useAsk(from, turn, advice);
  const [openAt, setOpenAt] = useState<number | null>(null);
  const now = Date.now();
  if (turn === null || got === undefined || got.pickNo !== turn.pickNo) return null;
  const told = toldOf(wanted(advice), got.read.headlines, now);
  if (told.length === 0) return null;
  const open = openAt === turn.pickNo;
  const names = told.map(({ row }) => surname(row.name, row.position));
  const words = chipWords(names);
  return (
    <div class="otd-news">
      <style>{CSS}</style>
      <button
        type="button"
        class="otd-news-chip"
        aria-expanded={open}
        aria-label={`${words}. Today's news about ${names.join(", ")}`}
        onClick={() => setOpenAt(open ? null : turn.pickNo)}
      >
        {words}
      </button>
      {open ? <Opened told={told} lastRead={got.read.lastRead} now={now} /> : null}
    </div>
  );
}

/** What the page puts in the panel's slot. */
export const turnNews =
  (from: TurnNewsFrom): TurnNewsSlotValue =>
  (advice, mine) => <TurnNews from={from} advice={advice} mine={mine} />;
