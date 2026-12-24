/**
 * The Week recap page: what happened in the last finished week, in fixed sentences filled
 * from the week's checked facts (no model, no cost): every game with the lead one first,
 * the awards, the power ranks, the next week, a copy for the league's group chat and a
 * copy of the facts for the person's own AI assistant.
 *
 * Team names are typed by other people: they are shown as text, never as markup.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GameTextOut, StoryGameOut, WeekStory } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { movementText } from "./PowerRankings";
import { loadStory, type LoadedStory } from "./story-load";

export interface StoryProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

export function Story(props: StoryProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [week, setWeek] = useState<number | null>(null);
  const [loaded, setLoaded] = useState<LoadedStory | null>(null);
  const [attempt, setAttempt] = useState(0);
  // The weeks the league has told so far and the one shown last: the picker stays on the
  // page (and keeps its keyboard focus) while another week loads or fails.
  const [weeks, setWeeks] = useState<readonly number[]>([]);
  const [shown, setShown] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadStory(fetch, serverUrl, token, platform, leagueId, week).then((result) => {
      if (!live) return;
      if (result.kind === "ok") {
        setWeeks(result.story.finishedWeeks);
        setShown(result.story.week);
      }
      setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, week, attempt]);
  return (
    <>
      {weeks.length > 1 && (
        <WeekPicker
          weeks={weeks}
          value={week ?? shown ?? weeks[weeks.length - 1]}
          onWeek={setWeek}
        />
      )}
      <StoryBody loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
    </>
  );
}

function StoryBody(props: {
  readonly loaded: LoadedStory | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded, onRetry } = props;
  if (loaded === null) return <Loading>Reading last week's games…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "none") return <p class="ots-status">{loaded.message}</p>;
  if (loaded.kind !== "ok") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      </div>
    );
  }
  return <StoryView story={loaded.story} />;
}

function WeekPicker(props: {
  readonly weeks: readonly number[];
  readonly value: number | undefined;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  return (
    <div class="otw-pick">
      <label>
        Week{" "}
        <select
          value={String(props.value)}
          onChange={(e) => props.onWeek(Number(e.currentTarget.value))}
        >
          {[...props.weeks].reverse().map((w) => (
            <option key={w} value={String(w)}>
              Week {w}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

/** Points as the platforms show them: one decimal, two when the second is not a 0. */
export function pts(value: number): string {
  const text = value.toFixed(2);
  return text.endsWith("0") ? text.slice(0, -1) : text;
}

/** "Team A 115.72, Team B 115.68", the winner's score first. */
export function scoreLine(g: StoryGameOut): string {
  return `${g.first.name} ${pts(g.first.points)}, ${g.second.name} ${pts(g.second.points)}`;
}

function StoryView(props: { readonly story: WeekStory }): JSX.Element {
  const { story } = props;
  const [lead, ...rest] = story.recap.games;
  return (
    <>
      <section class="ots-card otw-lead" aria-labelledby="otw-title">
        <h2 id="otw-title">Week {story.week} recap</h2>
        {story.playoff && (
          <p>
            <span class="otw-tag">Playoff week</span>
          </p>
        )}
        {lead === undefined ? (
          <p>{story.recap.headline}</p>
        ) : (
          <GameBlock story={story} text={lead} level={3} />
        )}
        {story.guillotine && (
          <p class="otl-note">
            This league has no head-to-head games, so this is scores and awards only.
          </p>
        )}
        {story.playoff && (
          <p class="otl-note">
            Playoff week: records, luck and head-to-head stay as the regular season left them.
          </p>
        )}
      </section>
      {rest.length > 0 && (
        <section class="ots-card" aria-labelledby="otw-games">
          <h2 id="otw-games">The other games</h2>
          {rest.map((t) => (
            <GameBlock key={t.game} story={story} text={t} level={3} />
          ))}
        </section>
      )}
      <Awards story={story} />
      <Power story={story} />
      <NextWeek story={story} />
      <Share story={story} />
    </>
  );
}

function GameBlock(props: {
  readonly story: WeekStory;
  readonly text: GameTextOut;
  readonly level: 3;
}): JSX.Element {
  const game = props.story.games[props.text.game];
  return (
    <div class="otw-game">
      <h3>{props.text.headline}</h3>
      {game !== undefined && <p class="otw-score">{scoreLine(game)}</p>}
      <p>{props.text.text}</p>
    </div>
  );
}

function Awards({ story }: { readonly story: WeekStory }): JSX.Element | null {
  if (story.recap.awards.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otw-awards">
      <h2 id="otw-awards">Awards</h2>
      <ul class="otw-list">
        {story.recap.awards.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </section>
  );
}

function Power({ story }: { readonly story: WeekStory }): JSX.Element | null {
  const rows = story.table.filter((t) => t.rank !== null);
  if (rows.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otw-power">
      <h2 id="otw-power">Power rankings after week {story.week}</h2>
      <table class="otl-table otw-power">
        <thead>
          <tr>
            <th scope="col">Rank</th>
            <th scope="col">Team</th>
            <th scope="col">Record</th>
            <th scope="col">Move</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.team}>
              <td>{t.rank}</td>
              <td class="otw-name">
                {t.name}
                {t.race !== null && (
                  <>
                    {" "}
                    <span class="otw-tag">{t.race === "in" ? "In on wins" : "Out on wins"}</span>
                  </>
                )}
              </td>
              <td>
                {t.record === null
                  ? "–"
                  : `${t.record.wins}-${t.record.losses}${t.record.ties > 0 ? `-${t.record.ties}` : ""}`}
              </td>
              <td>
                <Move rank={t.rank ?? 0} previous={t.previousRank} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Move(props: { readonly rank: number; readonly previous: number | null }): JSX.Element {
  const m = movementText(props.previous === null ? 0 : props.previous - props.rank, props.previous);
  return (
    <span aria-label={m.words} title={m.words}>
      {m.glyph}
    </span>
  );
}

function NextWeek({ story }: { readonly story: WeekStory }): JSX.Element | null {
  if (story.recap.watch === null) return null;
  return (
    <section class="ots-card" aria-labelledby="otw-next">
      <h2 id="otw-next">Next week</h2>
      <p>{story.recap.watch}</p>
    </section>
  );
}

function useCopy(): { said: string; copy: (text: string, what: string) => void } {
  const [said, setSaid] = useState("");
  const copy = (text: string, what: string): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setSaid("Copying isn't available here.");
      return;
    }
    clipboard.writeText(text).then(
      () => setSaid(`Copied ${what}.`),
      () => setSaid("Couldn't copy: the browser said no."),
    );
  };
  return { said, copy };
}

function Share({ story }: { readonly story: WeekStory }): JSX.Element {
  const { said, copy } = useCopy();
  return (
    <section class="ots-card" aria-labelledby="otw-share">
      <h2 id="otw-share">Share it</h2>
      <p class="otw-chat">{story.recap.chat}</p>
      <div class="otw-copy">
        <button
          type="button"
          class="otl-refresh"
          onClick={() => copy(story.recap.chat, "the group chat version")}
        >
          Copy for the group chat
        </button>
        <button
          type="button"
          class="otl-refresh"
          onClick={() => copy(story.recap.ai, "the facts for your AI")}
        >
          Copy for your own AI
        </button>
        <span role="status">{said}</span>
      </div>
      <p class="otl-note">
        "Copy for your own AI" puts the week's facts and instructions on your clipboard, to paste
        into an assistant you already use for a longer, funnier write-up. The team and player names
        in them go with it, wherever you paste it.
      </p>
    </section>
  );
}
