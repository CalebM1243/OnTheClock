/**
 * Pick the winners (issue #2232): every NFL game of a week, two large buttons each, and
 * how your picks have done against always taking the favorite. A pick can change until
 * its game starts; the server keeps the clock.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PickGame, PicksIn, PicksOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { ShareButton } from "../share/ShareButton";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { logoUrl } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { changePicks, loadPicks, type Loaded, type PicksFetch, type Week } from "./load";
import { favoredLine, isOver, leftToPick, outcome, stateLine, tallyLines, weekName } from "./words";

export interface PicksAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: PicksFetch;
}

const LINE = "Pick every NFL game. A pick can change until kickoff.";

/** The week asked for, what is kept of it, and changes to it. */
function usePicks(props: PicksAppProps, token: string) {
  const { fetch, serverUrl } = props;
  const [asked, setAsked] = useState<Week | null>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Only the newest request's answer is shown.
  const latest = useRef(0);
  const take = (request: Promise<Loaded>, onProblem: (message: string) => void): void => {
    const mine = ++latest.current;
    void request.then((got) => {
      if (mine !== latest.current) return;
      if (got.kind === "problem") onProblem(got.message);
      else setLoaded(got);
    });
  };
  useEffect(() => {
    // The week on screen stays while another is read, so the buttons keep the focus.
    setLoaded((was) => (was?.kind === "ok" ? was : null));
    setRefused(null);
    take(loadPicks(fetch, serverUrl, token, asked), (message) =>
      setLoaded({ kind: "problem", message }),
    );
  }, [fetch, serverUrl, token, asked, attempt]);
  const change = (week: Week, what: PicksIn): void => {
    setRefused(null);
    take(changePicks(fetch, serverUrl, token, week, what), (message) => {
      setRefused(message);
      // What the server holds now, so a game that has started shows as such.
      take(loadPicks(fetch, serverUrl, token, week), () => undefined);
    });
  };
  return { loaded, refused, setAsked, change, retry: () => setAttempt((n) => n + 1) };
}

export function PicksApp(props: PicksAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const picks = usePicks(props, token);
  const { loaded } = picks;
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  if (signedOut) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="picks" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} help="picks" heading="Pick the winners" line={LINE} />
      {loaded === null && <Loading shape="rows">Reading the games…</Loading>}
      {loaded?.kind === "problem" && (
        <Problem page what="this week's games" message={loaded.message} onRetry={picks.retry} />
      )}
      {loaded?.kind === "ok" && (
        <WeekView
          picks={loaded.picks}
          refused={picks.refused}
          onWeek={(week) => picks.setAsked({ season: loaded.picks.season, week })}
          onChange={(what) => picks.change(loaded.picks, what)}
        />
      )}
      <SiteFooter />
    </div>
  );
}

function WeekView(props: {
  readonly picks: PicksOut;
  readonly refused: string | null;
  readonly onWeek: (week: number) => void;
  readonly onChange: (what: PicksIn) => void;
}): JSX.Element {
  const { picks } = props;
  return (
    <>
      {isOver(picks) && (
        <p class="ots-card">
          The {picks.season} season is over. Picks open again once the next schedule is out, in May.
        </p>
      )}
      <WeekNav picks={picks} onWeek={props.onWeek} />
      <Record picks={picks} />
      {props.refused !== null && (
        <p class="otd-problem" role="alert">
          {props.refused}
        </p>
      )}
      <ul class="otn-games">
        {picks.games.map((game) => (
          <Game key={game.id} game={game} onChange={props.onChange} />
        ))}
      </ul>
      <p class="otn-left" role="status">
        {leftWords(picks)}
      </p>
    </>
  );
}

function leftWords(picks: PicksOut): string {
  const left = leftToPick(picks);
  if (left > 0) return `${left} still to pick.`;
  return picks.games.some((g) => g.open) ? "All picked. Change any until it starts." : "";
}

function WeekNav(props: {
  readonly picks: PicksOut;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  const { weeks, week } = props.picks;
  const at = weeks.indexOf(week);
  const step = (by: number, label: string): JSX.Element => {
    const to = weeks[at + by];
    return (
      <button
        type="button"
        class="ot-btn"
        aria-disabled={to === undefined}
        onClick={() => to !== undefined && props.onWeek(to)}
      >
        {label}
      </button>
    );
  };
  return (
    <nav class="otn-weeks" aria-label="Week">
      {step(-1, "Earlier")}
      <h2>{weekName(week)}</h2>
      {step(1, "Later")}
    </nav>
  );
}

function Record({ picks }: { readonly picks: PicksOut }): JSX.Element | null {
  const lines = tallyLines(picks);
  if (lines.length === 0) return null;
  return (
    <section class="ots-card otn-record" aria-label="Your record">
      {lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
      {picks.thisWeek.of > 0 && (
        <ShareButton
          label="Share my week"
          load={() => import("../share/picks-sheet").then((m) => m.PicksSheet)}
          sheet={{ picks }}
        />
      )}
    </section>
  );
}

function Game(props: {
  readonly game: PickGame;
  readonly onChange: (what: PicksIn) => void;
}): JSX.Element {
  const { game, onChange } = props;
  const how = outcome(game);
  const pick = (side: string): void =>
    onChange({
      picks: [{ game: game.id, side: game.pick === side ? null : side }],
      setSure: false,
      sure: null,
    });
  return (
    <li class="ots-card otn-game" data-game={game.id}>
      <p class="otn-when">
        <span>{stateLine(game)}</span>
        {how !== null && (
          <strong class="otn-how" data-how={how}>
            {how}
          </strong>
        )}
      </p>
      <div class="otn-sides" role="group" aria-label={`${game.away} at ${game.home}`}>
        <Side game={game} side="away" onPick={pick} />
        <Side game={game} side="home" onPick={pick} />
      </div>
      {game.pick !== null && (game.open || game.sure) && (
        <button
          type="button"
          class="otn-sure"
          aria-pressed={game.sure}
          disabled={!game.open}
          onClick={() => onChange({ picks: [], setSure: true, sure: game.sure ? null : game.id })}
        >
          {game.sure ? "★ Sure pick: counts double" : "☆ Make it my sure pick"}
        </button>
      )}
    </li>
  );
}

function Side(props: {
  readonly game: PickGame;
  readonly side: "away" | "home";
  readonly onPick: (team: string) => void;
}): JSX.Element {
  const { game, side } = props;
  const team = game[side];
  const record = side === "away" ? game.awayRecord : game.homeRecord;
  const favored = favoredLine(game, team);
  return (
    <button
      type="button"
      class="otn-side"
      aria-pressed={game.pick === team}
      disabled={!game.open}
      onClick={() => props.onPick(team)}
    >
      <Logo team={team} />
      <span class="otn-team">
        <strong>{team}</strong>
        <small>{[side === "home" ? "at home" : "away", record].filter(Boolean).join(" · ")}</small>
        {favored !== "" && <small>{favored}</small>}
      </span>
    </button>
  );
}

/** The club's logo; its place stays empty where there is none or it doesn't arrive. */
function Logo({ team }: { readonly team: string }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const src = logoUrl(team);
  if (failed || src === "") return <span class="otn-logo" aria-hidden="true" />;
  return (
    <img
      class="otn-logo"
      alt=""
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      src={src}
    />
  );
}
