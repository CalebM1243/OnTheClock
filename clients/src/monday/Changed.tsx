/** "What changed since last Monday": who moved the most, and the week's news of him. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Changes, MondayDraftOut, NewsOut } from "../core/api.gen";
import type { Client } from "../practice/load";
import { changeWords } from "../site/change-words";
import { newsOf } from "./load";
import { dayOf, movedWords, wayOf, whoWords } from "./model";
import { Face } from "./TeamList";

const NO_NEWS: ReadonlyMap<string, NewsOut> = new Map();

/** The news is of the last days, so only the newest Monday asks for it. */
function useNews(client: Client, wanted: boolean): ReadonlyMap<string, NewsOut> {
  const [news, setNews] = useState(NO_NEWS);
  useEffect(() => {
    setNews(NO_NEWS);
    if (!wanted) return undefined;
    let live = true;
    void newsOf(client).then((got) => {
      if (live) setNews(got);
    });
    return () => {
      live = false;
    };
  }, [wanted]);
  return news;
}

const said = (row: NewsOut): string =>
  row.facts.map((fact) => changeWords(fact, row.position)).join(" ");

const WAYS = { up: "Up", down: "Down" } as const;

export function Changed(props: {
  readonly client: Client;
  readonly draft: MondayDraftOut;
  readonly changes: Changes | null;
  readonly newest: boolean;
}): JSX.Element | null {
  const { draft, changes, newest } = props;
  const moved = changes?.moved ?? [];
  const news = useNews(props.client, newest && moved.length > 0);
  if (changes === null) return null;
  return (
    <section class="ots-card" aria-labelledby="omo-changed">
      <h2 id="omo-changed">What changed since {dayOf(changes.since)}</h2>
      {changes.replayed && (
        <p class="omo-note">
          Your league or the way we pick changed too. So we drafted the older list again the new
          way, and compare with that.
        </p>
      )}
      {moved.length === 0 && <p>No player moved two places or more.</p>}
      <ul class="omo-moved">
        {moved.map((player) => {
          const way = wayOf(player);
          const row = news.get(player.playerId);
          return (
            <li key={player.playerId} class="ot-taps">
              <Face player={player} />
              <span class="omo-who">
                <strong>{player.name}</strong>
                <span>{movedWords(player)}</span>
                <small>{whoWords(draft, player)}</small>
                {row !== undefined && <small class="omo-news">{said(row)}</small>}
              </span>
              {way !== null && (
                <span class="omo-way" data-way={way}>
                  {WAYS[way]}
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
