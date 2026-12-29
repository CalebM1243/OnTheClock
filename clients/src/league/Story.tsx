/**
 * The Week recap page: what happened in the last finished week, in fixed sentences filled
 * from the week's checked facts (no model, no cost): every game with the lead one first,
 * the awards, the power ranks, the next week, a copy for the league's group chat and a
 * copy of the facts for the person's own AI assistant.
 *
 * Team names are typed by other people: they are shown as text, never as markup.
 */
import type { ComponentChildren, JSX } from "preact";
import { CorrectedLine, EspnCorrectedLine } from "../corrections/Line";
import { Tap, withNames } from "../player/Tap";
import { useEffect, useState } from "preact/hooks";

import type { GameTextOut, StoryAwardEntryOut, WeekStory } from "../core/api.gen";
import { takeAskedWeek } from "./asked-week";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { More } from "./More";
import { Problem } from "../site/Problem";
import { Stale } from "./Stale";
import { NeedsKey } from "./NeedsKey";
import { TeamTap } from "./TeamTap";
import { movementText } from "./PowerRankings";
import { PastGameButton } from "./PastGameButton";
import { gamePts, pts } from "./pts";
import { GameRows } from "./GameRows";
import { BestStarters, LeadScore, pictured, type LeadSide } from "./LeadGame";
import { PicturesFrom } from "./pics";
import { orderGames, raceMark } from "./title-race";
import { YOU } from "./names";
import { Figure, TeamRow, toneOf } from "./TeamRow";
import { RecapLink } from "../share/RecapLink";
import { ShareWeek } from "../share/ShareWeek";
import type { TextStore } from "../dashboard/remembered";
import { loadStory, type LoadedStory } from "./story-load";
import { useShort } from "./two-columns";
import { inYourWords } from "./you-words";
import { useVoice, type Asked } from "./story-written";

export interface StoryProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** Sleeper username ("" for ESPN), so the answer can say which team is the asker's. */
  readonly username?: string | undefined;
  /** Where the share card remembers a team and a choice; without it there is no card. */
  readonly storage?: TextStore | undefined;
  /** Opens another League tab: the recap's short power ranking links to the whole one. */
  readonly onOpenTab?: ((id: string) => void) | undefined;
}

export function Story(props: StoryProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [week, setWeek] = useState<number | null>(takeAskedWeek);
  const [loaded, setLoaded] = useState<LoadedStory | null>(null);
  const [attempt, setAttempt] = useState(0);
  // The weeks the league has told so far and the one shown last: the picker stays on the
  // page (and keeps its keyboard focus) while another week loads or fails.
  const [weeks, setWeeks] = useState<readonly number[]>([]);
  const [shown, setShown] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadStory(fetch, serverUrl, token, platform, leagueId, week, username).then((result) => {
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
  }, [fetch, serverUrl, token, platform, leagueId, week, username, attempt]);
  const at = week ?? shown;
  return (
    <div class="otl-page">
      {at !== null && (
        <div class="otw-top">
          <div class="otl-headline">
            <h2 id="otw-title" data-page-heading>
              Week {at} recap
            </h2>
            {weeks.length > 1 && <WeekPicker weeks={weeks} value={at} onWeek={setWeek} />}
          </div>
        </div>
      )}
      {at !== null && platform === "sleeper" && username ? (
        <CorrectedLine
          serverUrl={serverUrl}
          fetch={fetch}
          token={token}
          leagueId={leagueId}
          username={username}
          week={at}
        />
      ) : null}
      {at !== null && platform === "espn" ? (
        <EspnCorrectedLine
          serverUrl={serverUrl}
          fetch={fetch}
          token={token}
          leagueId={leagueId}
          week={at}
        />
      ) : null}
      <StoryBody
        loaded={loaded}
        platform={platform}
        keep={props.storage && { storage: props.storage, leagueId }}
        asked={{ serverUrl, fetch, token, platform, leagueId, storage: props.storage }}
        onRetry={() => setAttempt((n) => n + 1)}
        onOpenTab={props.onOpenTab}
      />
    </div>
  );
}

/** Where a team picked for the share card is remembered. */
interface Keep {
  readonly storage: TextStore;
  readonly leagueId: string;
}

function StoryBody(props: {
  readonly keep: Keep | undefined;
  readonly asked: Asked;
  readonly loaded: LoadedStory | null;
  readonly platform: Platform;
  readonly onRetry: () => void;
  readonly onOpenTab: StoryProps["onOpenTab"];
}): JSX.Element {
  const { loaded, onRetry } = props;
  if (loaded === null) return <Loading>Reading last week's games…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind === "none") return <p class="ots-status">{loaded.message}</p>;
  if (loaded.kind !== "ok") {
    return <Problem page what="the week recap" message={loaded.message} onRetry={onRetry} />;
  }
  return (
    <PicturesFrom platform={props.platform}>
      <StoryView
        // Another week is another page: its open games are closed and forgotten.
        key={loaded.story.week}
        story={loaded.story}
        keep={props.keep}
        asked={props.asked}
        onOpenTab={props.onOpenTab}
      />
    </PicturesFrom>
  );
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

/** What stands for your own team in the rows: "You". */
const shownAs = (story: WeekStory, team: number): string | undefined =>
  team === story.mine ? "You" : undefined;

/** The same team in a list of teams, where the name stays. */
const listedAs = (story: WeekStory, team: { team: number; name: string }): string =>
  team.team === story.mine ? `${team.name}${YOU}` : team.name;

function StoryView({
  story: built,
  keep,
  asked,
  onOpenTab,
}: {
  readonly story: WeekStory;
  readonly keep: Keep | undefined;
  readonly asked: Asked;
  readonly onOpenTab: StoryProps["onOpenTab"];
}): JSX.Element {
  const voiced = useVoice(built, asked);
  const { choice } = voiced;
  // A written style keeps its names: "you" only fits the built-in sentences.
  const story = voiced.story === built ? inYourWords(built) : voiced.story;
  const { lead, others, out } = orderGames(story);
  const ranked = story.table.some((t) => t.rank !== null);
  // Two columns where there is room: the games, then what they add up to; under both, what
  // comes next and the copies. Down the page in one column the order is the same.
  // A playoff week with no games is a league that has no playoffs: ESPN's guillotine
  // leagues are read this way from week 15.
  const gameless = story.playoff && story.games.length === 0;
  return (
    <>
      <Pair two={ranked || story.recap.awards.length > 0}>
        <div class="otw-col">
          <section class="ots-card otw-lead" aria-labelledby="otw-title">
            {story.playoff && !gameless && (
              <p>
                <span class="otl-tag">Playoff week</span>
              </p>
            )}
            {choice}
            {lead === undefined ? (
              <NoGames story={story} />
            ) : (
              <LeadGame story={story} text={lead} />
            )}
            {story.games.length === 0 && !story.guillotine && !gameless && (
              <p class="otl-note">
                There are no head-to-head games for this week, so this is scores and awards only.
              </p>
            )}
            {story.playoff && !gameless && (
              <p class="otl-note">
                Playoff week: records, luck and head-to-head stay as the regular season left them.
              </p>
            )}
            {story.recap.record && <p class="otl-note">{story.recap.record}</p>}
            <div class="otw-copy">
              <CopyChat story={story} />
              {keep && <ShareWeek story={story} {...keep} />}
              <RecapLink {...asked} week={story.week} />
              <a class="ot-btn" data-wrap="true" href={`/app/leaders/#week-${story.week}`}>
                The NFL's best of the week
              </a>
            </div>
          </section>
          <Games story={story} id="otw-games" title="The other games" texts={others} />
          <Games story={story} id="otw-out" title="Teams already out" texts={out} />
          {story.games.length === 0 && <Scores story={story} />}
        </div>
        <div class="otw-col">
          <Awards story={story} />
          <Power story={story} onOpenTab={onOpenTab} />
        </div>
      </Pair>
      <Pair two={story.recap.watch !== null}>
        <NextWeek story={story} />
        <Share story={story} />
      </Pair>
    </>
  );
}

function Games(props: {
  readonly story: WeekStory;
  readonly id: string;
  readonly title: string;
  readonly texts: readonly GameTextOut[];
}): JSX.Element | null {
  const { story, id, title, texts } = props;
  if (texts.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <ul class="otl-teams otw-games otl-scoreboxes">
        {texts.map((t) => (
          <li
            key={t.game}
            class="otl-scorebox"
            data-mine={isMine(story.mine, teamsOf(story.games[t.game]))}
          >
            <GameBlock story={story} text={t} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** For a panel's `data-mine`: there when my team is one of `teams`. */
function isMine(mine: number | null, teams: readonly number[]): "" | undefined {
  return mine !== null && teams.includes(mine) ? "" : undefined;
}

/** A played game's two team numbers. */
const teamsOf = (game: Game | undefined): number[] =>
  game === undefined ? [] : [game.first.team, game.second.team];

function RaceTag(props: { readonly game: Game | undefined }): JSX.Element | null {
  const mark = raceMark(props.game);
  return mark === null ? null : (
    <p>
      <span class="otl-tag">{mark}</span>
    </p>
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
        <TeamTap
          key={t.team}
          team={t.team}
          name={t.name}
          mine={t.team === story.mine}
          size="l"
          alone
        />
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

type Game = WeekStory["games"][number];

/** A built-in sentence, its players' names opening them. */
const said = (text: GameTextOut) => withNames(text.text, text.players ?? []);

/** A game's two figures. Once a two-week matchup is decided, they are the ones that
 * decided it. */
function figuresOf(game: Game): readonly [string, string] {
  const { half, totalFirst, totalSecond } = game;
  return half === 2 && typeof totalFirst === "number" && typeof totalSecond === "number"
    ? gamePts(totalFirst, totalSecond)
    : gamePts(game.first.points, game.second.points);
}

/** The game that leads the page, your side first. */
function LeadGame(props: { readonly story: WeekStory; readonly text: GameTextOut }): JSX.Element {
  const { story, text } = props;
  const game = story.games[text.game];
  const [first, second] = game === undefined ? ["", ""] : figuresOf(game);
  const side = (from: Game["first"], points: string): LeadSide => ({
    ...from,
    points,
    shown: shownAs(story, from.team),
  });
  const sides = game === undefined ? [] : [side(game.first, first), side(game.second, second)];
  if (game?.second.team === story.mine) sides.reverse();
  return (
    <div class="otl-game">
      <RaceTag game={game} />
      <h3>{text.headline}</h3>
      {game !== undefined && <LeadScore sides={sides} winner={game.winner} mine={story.mine} />}
      {game?.half !== null && game?.half !== undefined && <TwoWeeks game={game} />}
      <p>{said(text)}</p>
      <BestStarters sides={sides} />
      {game !== undefined && <PastGameButton game={game} mine={story.mine} />}
    </div>
  );
}

function GameBlock(props: { readonly story: WeekStory; readonly text: GameTextOut }): JSX.Element {
  const { story, text } = props;
  const game = story.games[text.game];
  const shownPts = game === undefined ? [] : figuresOf(game);
  return (
    <div class="otl-game">
      <RaceTag game={game} />
      <h3>{text.headline}</h3>
      {game !== undefined && (
        <GameRows
          opens
          sides={[game.first, game.second].map((side, i) => ({
            ...side,
            points: shownPts[i] ?? null,
            shown: shownAs(story, side.team),
          }))}
          winner={game.winner}
          mine={story.mine}
        />
      )}
      {game?.half !== null && game?.half !== undefined && <TwoWeeks game={game} />}
      <p>{said(text)}</p>
      {game !== undefined && <PastGameButton game={game} mine={story.mine} />}
    </div>
  );
}

/** Under a game that is one week of a two-week matchup: which week, or once it is decided
 * this week's own points (the figures above are both weeks'). */
function TwoWeeks({ game }: { readonly game: WeekStory["games"][number] }): JSX.Element {
  const { half, totalFirst, totalSecond, first, second, unsure } = game;
  // `unsure`: ESPN's total isn't the two weeks added up, so no week is shown by itself.
  const both = unsure !== true && typeof totalFirst === "number" && typeof totalSecond === "number";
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
          <li key={t.team} class="ot-taps">
            <TeamRow
              opens
              team={t.team}
              name={listedAs(story, t)}
              mine={t.team === story.mine}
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
      <ul class="otl-teams otw-awards">
        {story.awards.flatMap((award) =>
          award.entries.map((entry) => (
            <li
              key={`${award.kind} ${entry.team} ${entry.playerId ?? entry.player ?? ""}`}
              class="ot-taps"
            >
              <AwardRow
                story={story}
                entry={entry}
                title={`${AWARD_NAMES[award.kind] ?? award.kind}${award.entries.length > 1 ? ", tied" : ""}`}
              />
            </li>
          )),
        )}
      </ul>
    </section>
  );
}

/** The awards by the names the recap's own sentences use (story/builtin.py, AWARD_LINES). */
const AWARD_NAMES: Readonly<Record<string, string>> = {
  high_score: "High score",
  low_score: "Low score",
  left_on_bench: "Most left on the bench",
  luckiest_win: "Luckiest win",
  toughest_loss: "Toughest loss",
  top_starter: "Top starter",
};

/** One award: a team's disc, or the player's face when a player won it. */
function AwardRow(props: {
  readonly story: WeekStory;
  readonly title: string;
  readonly entry: StoryAwardEntryOut;
}): JSX.Element {
  const { story, title, entry } = props;
  const team = shownAs(story, entry.team) ?? entry.name;
  const player = entry.player ?? null;
  return (
    <>
      {player === null ? (
        <TeamTap team={entry.team} name={entry.name} mine={entry.team === story.mine} size="m" />
      ) : (
        <Tap player={pictured({ ...entry, name: player })} />
      )}
      <span class="otl-team-words">
        <span class="otl-kicker">{title}</span>{" "}
        <strong class="otl-team-name">{player === null ? team : `${player} (${team})`}</strong>
      </span>{" "}
      <Figure>{pts(entry.points)}</Figure>
    </>
  );
}

const TOP_RANKED = 3;

/** The top three and you; the whole ranking is its own page. All of it when your team
 * isn't known, or when a link would hide one row at most. */
function Power(props: {
  readonly story: WeekStory;
  readonly onOpenTab: StoryProps["onOpenTab"];
}): JSX.Element | null {
  const { story, onOpenTab } = props;
  const all = story.table.filter((t) => t.rank !== null);
  if (all.length === 0) return null;
  const short = all.filter((t, i) => i < TOP_RANKED || t.team === story.mine);
  const cut = onOpenTab !== undefined && story.mine !== null && all.length - short.length > 1;
  const rows = cut ? short : all;
  return (
    <section class="ots-card" aria-labelledby="otw-power">
      <h2 id="otw-power">Power rankings after week {story.week}</h2>
      <ol class="otl-teams">
        {rows.map((t) => (
          <li key={t.team} class="ot-taps">
            <TeamRow
              opens
              team={t.team}
              name={listedAs(story, t)}
              mine={t.team === story.mine}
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
      {cut && (
        <button type="button" class="otl-refresh otl-show-all" onClick={() => onOpenTab("power")}>
          All {all.length} teams
        </button>
      )}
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
      <ul class="otl-teams otw-games otw-ahead otl-scoreboxes">
        {story.nextGames.map((game) => (
          <li
            key={game.first}
            class="otl-scorebox"
            data-mine={isMine(story.mine, [game.first, game.second])}
          >
            <span class="otl-game">
              <GameRows
                opens
                sides={[
                  {
                    team: game.first,
                    name: game.firstName,
                    points: null,
                    shown: shownAs(story, game.first),
                  },
                  {
                    team: game.second,
                    name: game.secondName,
                    points: null,
                    shown: shownAs(story, game.second),
                  },
                ]}
                winner={null}
                mine={story.mine}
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

/** The group chat's version, at hand in the first screen (issue #1710). */
function CopyChat({ story }: { readonly story: WeekStory }): JSX.Element {
  const { said, copy } = useCopy();
  return (
    <>
      <button
        type="button"
        class="otl-refresh"
        onClick={() => copy(story.recap.chat, "the group chat version")}
      >
        Copy for the chat
      </button>
      <span class="otw-copied" role="status">
        {said}
      </span>
    </>
  );
}

function Share({ story }: { readonly story: WeekStory }): JSX.Element {
  const { said, copy } = useCopy();
  // It says the page's own headlines once more, so in one column it waits behind a line.
  const short = useShort();
  const chat = <p class="otw-chat">{story.recap.chat}</p>;
  return (
    <section class="ots-card" aria-labelledby="otw-share">
      <h2 id="otw-share">Share it</h2>
      {short ? <More label="Read it first">{chat}</More> : chat}
      <div class="otw-copy">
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
