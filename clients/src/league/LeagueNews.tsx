/** "This week in your league" (#3046): what the week's NFL news did to the players somebody
 * here drafted or has, on the Off-season tab. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LeagueNewsOut, LeagueNewsRow } from "../core/api.gen";
import { PlayerCell } from "../ui/PlayerPic";
import { dayTitle } from "../today/words";
import type { TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "./load";
import { loadLeagueNews, type LoadedLeagueNews } from "./league-news-load";
import { whatHappened, whose } from "./league-news-words";

export interface LeagueNewsProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly leagueId: string;
  readonly platform: "sleeper" | "espn";
}

export const SEEN_KEY = "ontheclock.leaguenews.seen.v1";
const SHOWN = 8;

/** The newest day this device has shown, by league. */
function seenDays(storage: TextStore): Record<string, string> {
  try {
    const kept: unknown = JSON.parse(storage.getItem(SEEN_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, string>) : {};
  } catch {
    return {};
  }
}

/** True when this week holds something newer than the last visit saw, and notes it seen. */
function useFresh(props: LeagueNewsProps, news: LeagueNewsOut | null, week: number): boolean {
  const [before] = useState(() => seenDays(props.storage)[props.leagueId] ?? "");
  const newest =
    week === 0
      ? (news?.rows
          .map((r) => r.day)
          .sort()
          .at(-1) ?? "")
      : "";
  useEffect(() => {
    if (newest === "") return;
    try {
      const all = { ...seenDays(props.storage), [props.leagueId]: newest };
      props.storage.setItem(SEEN_KEY, JSON.stringify(all));
    } catch {
      // Blocked storage: the dot shows again next time.
    }
  }, [newest]);
  return newest > before;
}

function useLeagueNews(props: LeagueNewsProps, week: number) {
  const { fetch, serverUrl, token, leagueId, platform, storage } = props;
  const [got, setGot] = useState<LoadedLeagueNews | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? "") : "";
    setGot(null);
    void loadLeagueNews(fetch, serverUrl, token, { platform, leagueId, username, week }).then(
      (read) => {
        if (live) setGot(read);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, platform, week, attempt]);
  return { got, retry: (): void => setAttempt((n) => n + 1) };
}

function Row(props: { readonly row: LeagueNewsRow; readonly today: string }): JSX.Element {
  const { row } = props;
  const player = {
    playerId: row.playerId,
    name: row.name,
    position: row.position,
    team: row.club ?? "",
  };
  return (
    <li data-mine={row.mine ? "" : undefined}>
      <PlayerCell source="sleeper" player={player} />
      <p>{whatHappened(row)}</p>
      <p class="otl-news-whose">
        <strong>{whose(row)}</strong> · {dayTitle(row.day, props.today)}
      </p>
    </li>
  );
}

function Rows({ news }: { readonly news: LeagueNewsOut }): JSX.Element {
  const [all, setAll] = useState(false);
  const shown = all ? news.rows : news.rows.slice(0, SHOWN);
  return (
    <>
      <ul class="otl-news-list">
        {shown.map((row) => (
          <Row key={`${row.playerId}-${row.kind}`} row={row} today={news.end} />
        ))}
      </ul>
      {!all && news.rows.length > SHOWN && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {news.rows.length}
        </button>
      )}
    </>
  );
}

function Steps(props: {
  readonly week: number;
  readonly weeks: number;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  const { week, weeks, onWeek } = props;
  return (
    <p class="otl-news-step">
      <button
        type="button"
        class="ot-btn"
        disabled={week >= weeks - 1}
        onClick={() => onWeek(week + 1)}
      >
        Week before
      </button>
      {week > 0 && (
        <button type="button" class="ot-btn" onClick={() => onWeek(week - 1)}>
          Week after
        </button>
      )}
    </p>
  );
}

/** A league that is playing, or with no draft, has nothing to tell; an ESPN one nobody
 * opened since its season ended says what to do. */
function NoNews({ state }: { readonly state: LeagueNewsOut["state"] }): JSX.Element | null {
  if (state !== "no_copy") return null;
  return (
    <section class="ots-card otl-news" aria-labelledby="otl-news-title">
      <h2 id="otl-news-title">Your league&apos;s news</h2>
      <p role="status">
        Open your league on ESPN once, with the extension, and last season&apos;s teams will show
        here.
      </p>
    </section>
  );
}

/** The week as read: still reading, couldn't be, empty, or its rows. */
function Week(props: {
  readonly got: LoadedLeagueNews | null;
  readonly week: number;
  readonly onRetry: () => void;
}): JSX.Element {
  const { got, week } = props;
  const news = got?.kind === "ok" ? got.news : null;
  return (
    <>
      {got === null && <p role="status">Reading the week…</p>}
      {got !== null && got.kind !== "ok" && (
        // An extra card: a quiet line, not the page's alarm.
        <p role="status">
          Couldn&apos;t read the league&apos;s news.{" "}
          <button type="button" class="ot-btn" onClick={props.onRetry}>
            Try again
          </button>
        </p>
      )}
      {news === null ? null : news.rows.length > 0 ? (
        <Rows key={week} news={news} />
      ) : (
        <p role="status">
          Nothing happened to your league&apos;s players in {week === 0 ? "the last" : "those"} 7
          days.
        </p>
      )}
    </>
  );
}

/** A week with nothing in it is a line, not a card; it stays one while the next is read. */
function useQuiet(got: LoadedLeagueNews | null): boolean {
  const quiet = useRef(false);
  if (got !== null) quiet.current = got.kind === "ok" && got.news.rows.length === 0;
  return quiet.current;
}

export function LeagueNews(props: LeagueNewsProps): JSX.Element | null {
  const [week, setWeek] = useState(0);
  const { got, retry } = useLeagueNews(props, week);
  const news = got?.kind === "ok" ? got.news : null;
  const fresh = useFresh(props, news, week);
  const quiet = useQuiet(got);
  if (news !== null && news.state !== "ok") return <NoNews state={news.state} />;
  const title = week === 0 ? "Your league, the last 7 days" : "Your league, an earlier week";
  return (
    <section
      class={quiet ? "otl-news" : "ots-card otl-news"}
      data-quiet={quiet ? "" : undefined}
      aria-label={title}
    >
      {quiet ? null : (
        <h2>
          {title}
          {fresh && week === 0 && <span class="otl-news-dot" role="img" aria-label="New" />}
        </h2>
      )}
      <Week got={got} week={week} onRetry={retry} />
      <Steps week={week} weeks={news?.weeks ?? 1} onWeek={setWeek} />
    </section>
  );
}
