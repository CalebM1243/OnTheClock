/**
 * The Week recap page: what happened in the last finished week, in fixed sentences filled
 * from the week's checked facts (no model, no cost): every game with the lead one first,
 * the awards, the power ranks, the next week, a copy for the league's group chat and a
 * copy of the facts for the person's own AI assistant.
 *
 * Team names are typed by other people: they are shown as text, never as markup.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GameTextOut, WeekStory } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { Problem } from "../site/Problem";
import { Stale } from "./Stale";
import { NeedsKey } from "./NeedsKey";
import { TeamDisc } from "../site/TeamDisc";
import { movementText } from "./PowerRankings";
import { gamePts } from "./pts";
import { GameRows } from "./GameRows";
import { Figure, TeamRow, toneOf } from "./TeamRow";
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
  const at = week ?? shown;
  return (
    <div class="otl-page">
      {at !== null && (
        <div class="otl-headline">
          <h2 id="otw-title" data-page-heading>
            Week {at} recap
          </h2>
          {weeks.length > 1 && <WeekPicker weeks={weeks} value={at} onWeek={setWeek} />}
        </div>
      )}
      <StoryBody loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
    </div>
  );
}

function StoryBody(props: {
  readonly loaded: LoadedStory | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded, onRetry } = props;
  if (loaded === null) return <Loading>Reading last week's games…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind === "none") return <p class="ots-status">{loaded.message}</p>;
  if (loaded.kind !== "ok") {
    return <Problem page what="the week recap" message={loaded.message} onRetry={onRetry} />;
  }
  return <StoryView story={loaded.story} />;
}

function WeekPicker(props: {
  readonly weeks: readonly number[];
  readonly value: number;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  return (
    <select
      aria-label="Week shown"
      value={String(props.value)}
      onChange={(e) => props.onWeek(Number(e.currentTarget.value))}
    >
      {[...props.weeks].reverse().map((w) => (
        <option key={w} value={String(w)}>
          Week {w}
        </option>
      ))}
    </select>
  );
}

function StoryView({ story }: { readonly story: WeekStory }): JSX.Element {
  const [lead, ...rest] = story.recap.games;
  const ranked = story.table.some((t) => t.rank !== null);
  // Two columns where there is room: the games, then what they add up to; under both, what
  // comes next and the copies. Down the page in one column the order is the same.
  return (
    <>
      <Pair two={ranked || story.recap.awards.length > 0}>
        <div class="otw-col">
          <section class="ots-card otw-lead" aria-labelledby="otw-title">
            {story.playoff && (
              <p>
                <span class="otl-tag">Playoff week</span>
              </p>
            )}
            {lead === undefined ? (
              <NoGames story={story} />
            ) : (
              <GameBlock story={story} text={lead} lead />
            )}
            {story.games.length === 0 && !story.guillotine && (
              <p class="otl-note">
                There are no head-to-head games for this week, so this is scores and awards only.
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
              <ul class="otl-teams otw-games">
                {rest.map((t) => (
                  <li key={t.game}>
                    <GameBlock story={story} text={t} />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {story.games.length === 0 && <Scores story={story} />}
        </div>
        <div class="otw-col">
          <Awards story={story} />
          <Power story={story} />
        </div>
      </Pair>
      <Pair two={story.recap.watch !== null}>
        <NextWeek story={story} />
        <Share story={story} />
      </Pair>
    </>
  );
}

/** Two parts of the page beside each other where there is room, when both have something. */
function Pair(props: { readonly two: boolean; readonly children: ComponentChildren }): JSX.Element {
  return <div class={props.two ? "otw-pair ots-beside" : "otw-pair"}>{props.children}</div>;
}

/** What leads a week without games: a guillotine's news with the team's disc, else the
 * recap's headline. */
function NoGames({ story }: { readonly story: WeekStory }): JSX.Element {
  if (!story.recap.lead) return <p>{story.recap.headline}</p>;
  const teams = story.champion ? [story.champion] : (story.knockedOut ?? []);
  return (
    <div class="otw-chop">
      {teams.map((t) => (
        <TeamDisc key={t.team} team={t.team} name={t.name} size="l" />
      ))}
      <p>
        <strong>{story.recap.lead}</strong>
      </p>
    </div>
  );
}

/** The mark beside a team in the scores list, in a guillotine week. */
function chopTag(story: WeekStory, team: number): JSX.Element | null {
  const out = (story.knockedOut ?? []).some((t) => t.team === team);
  const word = story.champion?.team === team ? "Last one standing" : out ? "Knocked out" : null;
  return word === null ? null : (
    <span class="otl-team-sub">
      <span class="otl-tag">{word}</span>
    </span>
  );
}

function GameBlock(props: {
  readonly story: WeekStory;
  readonly text: GameTextOut;
  /** The game that leads the page. */
  readonly lead?: boolean;
}): JSX.Element {
  const { story, text, lead } = props;
  const game = story.games[text.game];
  // Once a two-week matchup is decided, the big figures are the ones that decided it.
  const decided =
    game?.half === 2 && typeof game.totalFirst === "number" && typeof game.totalSecond === "number";
  const shownPts =
    game === undefined
      ? []
      : decided
        ? gamePts(game.totalFirst, game.totalSecond)
        : gamePts(game.first.points, game.second.points);
  return (
    <div class="otl-game">
      <h3>{text.headline}</h3>
      {game !== undefined && (
        <GameRows
          sides={[game.first, game.second].map((side, i) => ({
            ...side,
            points: shownPts[i] ?? null,
          }))}
          winner={game.winner}
          mine={null}
          lead={lead === true}
        />
      )}
      {game?.half !== null && game?.half !== undefined && <TwoWeeks game={game} />}
      <p>{text.text}</p>
    </div>
  );
}

/** Under a game that is one week of a two-week matchup: which week, or once it is decided
 * this week's own points (the figures above are both weeks'). */
function TwoWeeks({ game }: { readonly game: WeekStory["games"][number] }): JSX.Element {
  const { half, totalFirst, totalSecond, first, second } = game;
  const both = typeof totalFirst === "number" && typeof totalSecond === "number";
  const week = gamePts(first.points, second.points).join(" to ");
  const soFar = both ? gamePts(totalFirst, totalSecond).join(" to ") : "";
  return (
    <p class="otl-note">
      {!both ? `Week ${half} of 2` : half === 2 ? `This week ${week}` : `Both weeks: ${soFar}`}
    </p>
  );
}

/** A league without head-to-head games: everyone's score, the best first. */
function Scores({ story }: { readonly story: WeekStory }): JSX.Element {
  const teams = [...story.table].sort((a, b) => (b.points ?? -1) - (a.points ?? -1));
  return (
    <section class="ots-card" aria-labelledby="otw-scores">
      <h2 id="otw-scores">Scores</h2>
      <ol class="otl-teams">
        {teams.map((t) => (
          <li key={t.team}>
            <TeamRow
              team={t.team}
              name={t.name}
              right={<Figure>{t.points === null ? "–" : t.points.toFixed(1)}</Figure>}
            >
              {chopTag(story, t.team)}
            </TeamRow>
          </li>
        ))}
      </ol>
    </section>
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
      <ol class="otl-teams">
        {rows.map((t) => (
          <li key={t.team}>
            <TeamRow
              team={t.team}
              name={t.name}
              place={t.rank}
              right={<Move rank={t.rank ?? 0} previous={t.previousRank} />}
            >
              <span class="otl-team-sub">
                {t.record !== null &&
                  `${t.record.wins}-${t.record.losses}${t.record.ties > 0 ? `-${t.record.ties}` : ""}`}{" "}
                {t.race !== null && (
                  <span class="otl-tag">{t.race === "in" ? "In on wins" : "Out on wins"}</span>
                )}
              </span>
            </TeamRow>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Move(props: { readonly rank: number; readonly previous: number | null }): JSX.Element {
  const by = props.previous === null ? 0 : props.previous - props.rank;
  const m = movementText(by, props.previous);
  return (
    <Figure tone={toneOf(by)}>
      <span aria-hidden="true">{m.glyph}</span>
      <span class="otl-sr">{m.words}</span>
    </Figure>
  );
}

function NextWeek({ story }: { readonly story: WeekStory }): JSX.Element | null {
  if (story.recap.watch === null) return null;
  return (
    <section class="ots-card" aria-labelledby="otw-next">
      <h2 id="otw-next">Next week</h2>
      <p>{story.recap.watch}</p>
      <ul class="otl-teams otw-games">
        {story.nextGames.map((game) => (
          <li key={game.first}>
            <span class="otl-game">
              <GameRows
                sides={[
                  {
                    team: game.first,
                    name: game.firstName,
                    points: null,
                  },
                  {
                    team: game.second,
                    name: game.secondName,
                    points: null,
                  },
                ]}
                winner={null}
                mine={null}
              />
            </span>
          </li>
        ))}
      </ul>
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
      () => setSaid("Your browser didn't allow copying."),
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
