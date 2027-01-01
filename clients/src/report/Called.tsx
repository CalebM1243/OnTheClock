/** The card "Did we call it?" in the report of a draft followed on the website (#3048). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { CalledAnswer, CalledCard, CalledPick, DraftSnapshot } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import type { DraftStore } from "../core/state";
import type { TagsFetch } from "../core/tags";
import {
  calledPath,
  chanceWords,
  firstGuess,
  hardest,
  headline,
  loadCalled,
  roundWords,
  sinceWords,
  teamName,
} from "./calls";
import { CALLED_CSS } from "./calls.styles";

/** While the picks are being counted the card asks again, for as long as this in all. */
const AGAIN_MS = 10_000;
const TRIES = 30;

export interface CalledFrom {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch?: unknown;
}

/** The answer for this draft; null until there is one. */
function useCalled(from: CalledFrom, path: string | null): CalledAnswer | null {
  const [answer, setAnswer] = useState<CalledAnswer | null>(null);
  useEffect(() => {
    const checked = checkServerUrl(from.serverUrl);
    if (path === null || !checked.ok) return;
    const get = (from.fetch ?? fetch) as TagsFetch;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let left = TRIES;
    let live = true;
    const look = async (): Promise<void> => {
      const got = await loadCalled(get, checked.url, from.token, path);
      if (!live) return;
      if (got !== null) setAnswer(got);
      left -= 1;
      if ((got === null || got.status === "working") && left > 0) {
        timer = setTimeout(() => void look(), AGAIN_MS);
      }
    };
    void look();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [path, from.serverUrl, from.token]);
  return answer;
}

/** One bar a round: filled as far as we named its picks, with a line where average pick
 * order would have been. */
function Rounds({ card }: { readonly card: CalledCard }): JSX.Element {
  const part = (count: number, of: number): string => `${Math.round((100 * count) / of)}%`;
  return (
    <figure class="otr-called-rounds">
      <figcaption>
        <span>By round</span>
        <span class="otr-called-key" data-ours="true">
          Picks we named
        </span>
        <span class="otr-called-key">Average pick order</span>
      </figcaption>
      <ol>
        {card.rounds.map((round) => (
          <li key={round.of}>
            <span class="otc-sr">{roundWords(round)}</span>
            <span class="otr-called-bar" aria-hidden="true">
              <i style={{ height: part(round.ours, round.picks) }} />
              <b style={{ bottom: part(round.average, round.picks) }} />
            </span>
            <span class="num" aria-hidden="true">
              {round.of}
            </span>
          </li>
        ))}
      </ol>
    </figure>
  );
}

function Picks(props: {
  readonly label: string;
  readonly rows: readonly CalledPick[];
  readonly snapshot: DraftSnapshot;
}): JSX.Element | null {
  if (props.rows.length === 0) return null;
  return (
    <div>
      <span class="otc-lineup-sub">{props.label}</span>
      <ul class="otc-report-picks" aria-label={props.label}>
        {props.rows.map((row) => (
          <li key={row.pickNo}>
            <span class="otc-lineup-words">
              <span class="otc-lineup-name">{row.name}</span>
              <span class="otc-lineup-sub">
                {row.position === null ? null : <span>{row.position}</span>}
                <span>
                  pick {row.pickNo}, {teamName(props.snapshot, row.slot)}
                </span>
              </span>
            </span>
            <span class="otc-report-paid num">{chanceWords(row.chance)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Ready(props: { readonly card: CalledCard; readonly snapshot: DraftSnapshot }) {
  const { card, snapshot } = props;
  const lines = [firstGuess(card), hardest(card, snapshot), sinceWords(card)];
  return (
    <>
      <p class="otr-called-big">{headline(card)}</p>
      <Rounds card={card} />
      {lines.map((line) =>
        line === null ? null : (
          <p class="otc-report-line" key={line}>
            {line}
          </p>
        ),
      )}
      <details class="otc-why otc-report-how">
        <summary>Best calls and biggest misses</summary>
        <div class="otr-called-lists">
          <Picks label="Best calls" rows={card.best} snapshot={snapshot} />
          <Picks label="Biggest misses" rows={card.missed} snapshot={snapshot} />
        </div>
        <p class="otc-report-line">
          The percent is the chance we gave him just before the pick. Your own picks, kept players
          and picks we know Sleeper made for someone aren&apos;t counted.
        </p>
      </details>
      <p class="otc-report-line">
        A good part of one draft is luck, so look at a few before you judge us.
      </p>
    </>
  );
}

export function Called(props: {
  readonly from: CalledFrom;
  readonly store: DraftStore;
}): JSX.Element | null {
  const [snapshot] = useState(() => props.store.state.live?.snapshot ?? null);
  const answer = useCalled(props.from, snapshot === null ? null : calledPath(snapshot));
  if (snapshot === null || answer === null || answer.status === "none") return null;
  const { card } = answer;
  return (
    <section class="otr-called" aria-label="Did we call it?">
      <style>{CALLED_CSS}</style>
      <div class="otc-report-head">
        <span class="otc-label">Did we call it?</span>
      </div>
      {card === null ? (
        <p class="otc-report-line" role="status">
          Counting how many picks we saw coming…
        </p>
      ) : (
        <Ready card={card} snapshot={snapshot} />
      )}
    </section>
  );
}
