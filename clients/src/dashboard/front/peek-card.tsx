/**
 * "See your league": the card itself, fetched only when someone asks for it. It finds the
 * visitor's Sleeper leagues, reads the chosen one and draws what its own numbers say. The
 * front page's way in (sign-in, or the invite note) is handed in and stands at the foot.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { teamPictureUrl } from "../../core/team-pictures";
import { headUrl } from "../../ui/PlayerPic";
import {
  seasonFacts,
  type NowFact,
  type SeasonFacts,
  type TeamFace,
  type WeekFact,
} from "./peek-facts";
import {
  findLeagues,
  PeekError,
  readLeague,
  type Fetch,
  type PeekFound,
  type PeekLeague,
  type PeekLeagueData,
  type ReadProblem,
} from "./peek-read";
import { SAMPLE_STATE, SAMPLE_USER, sampleLeague } from "./peek-sample";
import * as words from "./peek-words";

type Loaded<T> = "loading" | { readonly problem: ReadProblem } | { readonly found: T };

const problemOf = (error: unknown): ReadProblem =>
  error instanceof PeekError ? error.problem : "offline";

/** A team's picture, or its first letter on a disc. Decoration: the name is beside it. */
function Disc(props: { readonly team: TeamFace }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const src = failed ? null : teamPictureUrl("sleeper", props.team.avatar);
  return (
    <span class="otp-disc" aria-hidden="true">
      {src === null ? (
        (props.team.name.match(/\p{L}|\d/u)?.[0] ?? "?").toUpperCase()
      ) : (
        <img
          src={src}
          alt=""
          width={40}
          height={40}
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
        />
      )}
    </span>
  );
}

/** One starter: his face (a defense has its letters), his spot and his points so far. */
function Starter(props: { readonly starter: NowFact["starters"][number] }): JSX.Element {
  const { id, spot, points } = props.starter;
  const [failed, setFailed] = useState(false);
  const src = failed ? "" : headUrl(id, "sleeper", "m");
  return (
    <li>
      <span class="otp-face" aria-hidden="true">
        {src === "" ? (
          /^[A-Z]{2,3}$/.test(id) ? (
            id
          ) : (
            ""
          )
        ) : (
          <img
            src={src}
            alt=""
            loading="lazy"
            decoding="async"
            referrerPolicy="no-referrer"
            onError={() => setFailed(true)}
          />
        )}
      </span>
      <small>{spot === "SUPER_FLEX" ? "SFLX" : spot}</small>
      <b>{words.points(points)}</b>
    </li>
  );
}

function Now(props: { readonly now: NowFact; readonly me: TeamFace }): JSX.Element {
  const { now } = props;
  return (
    <section class="otp-now" aria-label={words.nowTitle(now.week, now.playoffs)}>
      <p class="otp-kicker">{words.nowTitle(now.week, now.playoffs)}</p>
      <div class="otp-score">
        <p>
          <Disc team={props.me} />
          <span>{props.me.name}</span>
          <strong>{words.points(now.mine)}</strong>
        </p>
        <p>
          <Disc team={now.opponent} />
          <span>{now.opponent.name}</span>
          <strong>{words.points(now.theirs)}</strong>
        </p>
      </div>
      {now.starters.length > 0 && (
        <ul class="otp-starters" aria-label="Your starters and their points so far">
          {now.starters.map((starter, at) => (
            <Starter key={`${starter.id}-${at}`} starter={starter} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** Each finished week as a bar: green for a win, red for a loss, a tick where the opponent
 * finished. A picture of numbers the sentences beside it already say. */
function Weeks(props: { readonly weeks: readonly WeekFact[] }): JSX.Element | null {
  const { weeks } = props;
  if (weeks.length < 2) return null;
  const top = Math.max(...weeks.flatMap((week) => [week.points, week.against ?? 0]), 1);
  const share = (value: number): string => `${Math.max(2, (value / top) * 100).toFixed(1)}%`;
  return (
    <>
      <div class="otp-weeks" role="img" aria-label={words.chartLabel(weeks)}>
        {weeks.map((week) => (
          <span
            key={week.week}
            class="otp-week"
            data-result={week.result ?? "none"}
            title={words.weekTitle(week)}
          >
            <i style={{ height: share(week.points) }} />
            {week.against !== null && <u style={{ bottom: share(week.against) }} />}
            <small>{week.week}</small>
          </span>
        ))}
      </div>
      <p class="otp-key" aria-hidden="true">
        {words.CHART_KEY}
      </p>
    </>
  );
}

function Season(props: { readonly facts: SeasonFacts }): JSX.Element {
  const { facts } = props;
  return (
    <>
      <div class="otp-lead">
        <Disc team={facts.me} />
        <p>
          <small>{facts.me.name}</small>
          <strong>{words.placeLine(facts)}</strong>
        </p>
        <p class="otp-record">
          <small>Record</small>
          <strong>{words.record(facts.wins, facts.losses, facts.ties)}</strong>
        </p>
      </div>
      {facts.champion && <p class="otp-champion">League champion</p>}
      {facts.now !== null && <Now now={facts.now} me={facts.me} />}
      <Weeks weeks={facts.weeks} />
      <ul class="otp-lines">
        {facts.points > 0 && <li>{words.pointsLine(facts)}</li>}
        {facts.allPlay !== null && (
          <li>
            {words.allPlayLine(facts.allPlay)} <b>{words.luckLine(facts.allPlay)}</b>
          </li>
        )}
        {facts.bench !== null && (
          <li>
            {words.benchLine(facts.bench)} <small>{words.BENCH_NOTE}</small>
          </li>
        )}
        {facts.best !== null && <li>{words.bestLine(facts.best, facts.topScores)}</li>}
      </ul>
    </>
  );
}

function Draft(props: { readonly data: PeekLeagueData }): JSX.Element {
  const { draft, league } = props.data;
  if (draft === null) {
    return (
      <div class="otp-lead">
        <p>
          <small>{league.teams} teams</small>
          <strong>Not drafted yet</strong>
        </p>
      </div>
    );
  }
  return (
    <>
      <div class="otp-lead">
        <p>
          <small>{words.draftDetails(draft)}</small>
          <strong>{words.draftWhen(draft)}</strong>
        </p>
      </div>
      <ul class="otp-lines">
        <li>{words.draftSlot(draft)}</li>
      </ul>
    </>
  );
}

function LeagueView(props: {
  readonly data: PeekLeagueData;
  readonly found: PeekFound;
}): JSX.Element {
  const { data, found } = props;
  const before = data.league.status === "pre_draft" || data.league.status === "drafting";
  const facts = before ? null : seasonFacts(data, found.state, found.user.userId);
  if (!before && facts === null) return <p class="otp-status">{words.PEEK_NO_TEAM}</p>;
  return facts === null ? <Draft data={data} /> : <Season facts={facts} />;
}

export interface PeekCardProps {
  /** The name to look up; null draws the sample league. */
  readonly username: string | null;
  readonly fetch?: Fetch;
  /** Leagues were found for this name: the page keeps it for after sign-in. */
  readonly onFound?: (username: string) => void;
  /** The front page's way in, drawn under what Handcuff adds. */
  readonly children?: ComponentChildren;
}

const foundOf = <T,>(loaded: Loaded<T>): T | null =>
  typeof loaded === "object" && "found" in loaded ? loaded.found : null;

interface PeekView {
  readonly found: Loaded<PeekFound>;
  readonly league: Loaded<PeekLeagueData>;
  readonly chosen: number;
  readonly choose: (at: number) => void;
}

/** The sample: found at once, with nobody asked. */
function sampleView(): Pick<PeekView, "found" | "league"> {
  const data = sampleLeague();
  return {
    found: { found: { user: SAMPLE_USER, state: SAMPLE_STATE, leagues: [data.league] } },
    league: { found: data },
  };
}

/** Finds the leagues under a name, then reads the chosen one; a late answer for another
 * name or league is dropped. */
function usePeek(
  username: string | null,
  fetcher: Fetch,
  onFound: ((username: string) => void) | undefined,
): PeekView {
  const [found, setFound] = useState<Loaded<PeekFound>>("loading");
  const [chosen, setChosen] = useState(0);
  const [league, setLeague] = useState<Loaded<PeekLeagueData>>("loading");

  useEffect(() => {
    let live = true;
    setChosen(0);
    setLeague("loading");
    if (username === null) {
      const sample = sampleView();
      setFound(sample.found);
      setLeague(sample.league);
      return;
    }
    setFound("loading");
    findLeagues(fetcher, username).then(
      (answer) => {
        if (!live) return;
        setFound({ found: answer });
        if (answer.leagues.length > 0) onFound?.(username.trim());
      },
      (error: unknown) => live && setFound({ problem: problemOf(error) }),
    );
    return () => {
      live = false;
    };
  }, [username]);

  const known = foundOf(found);
  const picked = known?.leagues[chosen];
  useEffect(() => {
    if (username === null || known === null || picked === undefined) return;
    let live = true;
    setLeague("loading");
    readLeague(fetcher, picked, known.state, known.user.userId).then(
      (answer) => live && setLeague({ found: answer }),
      (error: unknown) => live && setLeague({ problem: problemOf(error) }),
    );
    return () => {
      live = false;
    };
  }, [picked?.leagueId]);

  return { found, league, chosen, choose: setChosen };
}

function Problem(props: { readonly children: string }): JSX.Element {
  return (
    <p class="otp-problem" role="alert">
      {props.children}
    </p>
  );
}

/** The card's middle: waiting, what went wrong, or the league. */
function Body(props: { readonly view: PeekView }): JSX.Element {
  const { found, league } = props.view;
  if (found === "loading") return <p class="otp-status">{words.PEEK_WAITING}</p>;
  if ("problem" in found) return <Problem>{words.PROBLEM_WORDS[found.problem]}</Problem>;
  if (found.found.leagues.length === 0)
    return <Problem>{words.noLeagues(found.found.user.name)}</Problem>;
  if (league === "loading") return <p class="otp-status">{words.PEEK_LEAGUE_WAITING}</p>;
  if ("problem" in league) return <Problem>{words.PROBLEM_WORDS[league.problem]}</Problem>;
  return <LeagueView data={league.found} found={found.found} />;
}

/** The league's name, the card's title, and the chooser when there are several. */
function Head(props: {
  readonly view: PeekView;
  readonly known: PeekFound;
  readonly picked: PeekLeague;
  readonly sample: boolean;
}): JSX.Element {
  const { view, known, picked } = props;
  return (
    <header>
      <p class="otp-kicker">{props.sample ? words.PEEK_SAMPLE_NOTE : picked.name}</p>
      <h2>{words.cardTitle(picked.status, picked.season, picked.season === known.state.season)}</h2>
      {known.leagues.length > 1 && (
        <div class="otp-leagues" role="group" aria-label="Your leagues">
          {known.leagues.map((one, at) => (
            <button
              key={one.leagueId}
              type="button"
              aria-pressed={at === view.chosen}
              onClick={() => {
                view.choose(at);
              }}
            >
              {one.name}
            </button>
          ))}
        </div>
      )}
    </header>
  );
}

export function PeekCard(props: PeekCardProps): JSX.Element {
  const fetcher: Fetch = props.fetch ?? ((url, init) => fetch(url, init));
  const view = usePeek(props.username, fetcher, props.onFound);
  const card = useRef<HTMLElement>(null);
  const known = foundOf(view.found);
  const picked = known?.leagues[view.chosen];
  const shown = foundOf(view.league) !== null;
  // The answer may land below the screen's edge on a phone: bring its top into view once.
  useEffect(() => {
    if (shown) card.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [shown]);
  const busy = view.found === "loading" || (picked !== undefined && view.league === "loading");
  return (
    <section class="otp" ref={card} aria-live="polite" aria-busy={busy}>
      <style>{PEEK_CSS}</style>
      {known !== null && picked !== undefined && (
        <Head view={view} known={known} picked={picked} sample={props.username === null} />
      )}
      <Body view={view} />
      {known !== null && picked !== undefined && shown && (
        <footer>
          <h3>{words.BRIDGE_TITLE}</h3>
          <p>{words.bridge(picked.status, picked.season === known.state.season)}</p>
          {props.children}
        </footer>
      )}
    </section>
  );
}

export const PEEK_CSS = `
.otp { background: var(--ot-surface); border-radius: var(--ot-radius-lg); box-shadow: 0 0 0 1px var(--ot-line); padding: 16px; display: flex; flex-direction: column; gap: 14px; scroll-margin: 12px; animation: otp-in var(--ot-slow, 240ms) ease-out; }
@keyframes otp-in { from { opacity: 0; transform: translateY(6px); } }
@media (prefers-reduced-motion: reduce) { .otp { animation: none; } }
.otp p, .otp ul, .otp h2, .otp h3 { margin: 0; }
.otp header { display: flex; flex-direction: column; gap: 4px; }
.otp-kicker { color: var(--ot-accent-text); font-size: var(--ot-text-sm); font-weight: 700; overflow-wrap: anywhere; }
.otp h2 { font: 700 var(--ot-text-title)/1 var(--ot-font-head); }
.otp-leagues { display: flex; gap: 8px; overflow-x: auto; padding: 6px 0 2px; scrollbar-width: none; }
.otp-leagues button { flex: none; max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-height: 44px; padding: 0 14px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line-strong); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otp-leagues button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); border-color: var(--ot-text); }
.otp-status { color: var(--ot-muted); font-size: var(--ot-text-base); padding: 18px 0; text-align: center; }
.otp-problem { color: var(--ot-bad); font-size: var(--ot-text-base); }
.otp-lead { display: flex; align-items: center; gap: 12px; }
.otp-lead p { display: flex; flex-direction: column; min-width: 0; }
.otp-lead small { color: var(--ot-muted); font-size: var(--ot-text-sm); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-lead strong { font: 700 var(--ot-text-display)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; white-space: nowrap; }
.otp-record { margin-left: auto !important; text-align: right; }
.otp-record strong { color: var(--ot-text-2); }
.otp-champion { align-self: flex-start; padding: 4px 12px; border-radius: var(--ot-radius-pill); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; font-size: var(--ot-text-sm); }
.otp-disc { flex: none; width: 40px; height: 40px; border-radius: 50%; overflow: hidden; display: flex; align-items: center; justify-content: center; background: var(--ot-raised); color: var(--ot-text-2); font-weight: 700; }
.otp-disc img { width: 100%; height: 100%; object-fit: cover; display: block; }
.otp-now { background: var(--ot-inset); border-radius: var(--ot-radius-md); padding: 12px; display: flex; flex-direction: column; gap: 10px; }
.otp-score { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.otp-score p { display: grid; grid-template-columns: 28px minmax(0, 1fr); align-items: center; column-gap: 8px; }
.otp-score .otp-disc { width: 28px; height: 28px; font-size: var(--ot-text-sm); }
.otp-score span { color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-score strong { grid-column: 1 / -1; font: 700 var(--ot-text-display)/1.05 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.otp-score p:last-child strong { color: var(--ot-muted); }
.otp-starters { list-style: none; padding: 0; display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; }
.otp-starters li { flex: 1 0 44px; display: flex; flex-direction: column; align-items: center; gap: 2px; }
.otp-face { width: 40px; height: 40px; border-radius: 50%; overflow: hidden; background: var(--ot-raised); display: flex; align-items: center; justify-content: center; color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; }
.otp-face img { width: 100%; height: 100%; object-fit: cover; display: block; }
.otp-starters small { color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 1.2; }
.otp-starters b { font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otp-weeks { display: flex; align-items: flex-end; gap: 4px; height: 96px; padding-bottom: 16px; position: relative; }
.otp-week { flex: 1; height: 100%; position: relative; display: flex; align-items: flex-end; }
.otp-week i { display: block; width: 100%; border-radius: var(--ot-radius-sm) var(--ot-radius-sm) 0 0; background: var(--ot-muted); }
.otp-week[data-result="won"] i { background: var(--ot-gain); }
.otp-week[data-result="lost"] i { background: var(--ot-loss); }
.otp-week u { position: absolute; left: -1px; right: -1px; height: 2px; background: var(--ot-text); }
.otp-week small { position: absolute; top: 100%; left: 0; right: 0; text-align: center; color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 16px; }
.otp-key { color: var(--ot-muted); font-size: var(--ot-text-xs); margin-top: -8px !important; }
.otp-lines { list-style: none; padding: 0; display: flex; flex-direction: column; color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otp-lines li { padding: 10px 0; border-top: 1px solid var(--ot-line); }
.otp-lines b { color: var(--ot-text); }
.otp-lines small { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otp footer { border-top: 1px solid var(--ot-line-strong); padding-top: 14px; display: flex; flex-direction: column; gap: 10px; }
.otp h3 { font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); }
.otp footer > p:first-of-type { color: var(--ot-text-2); font-size: var(--ot-text-base); }
`;
