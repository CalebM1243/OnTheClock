/**
 * The draft rewind page: enter your Sleeper username, pick one of your past drafts, and
 * see it replayed with Handcuff's advice in your seat, pick by pick, scored on the
 * real season. Read-only.
 */
import { isSleeperId } from "../site/sleeper-id";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { usernameProblem } from "../core/username";
import { useEffect, useState } from "preact/hooks";

import type {
  DraftRewindOut,
  RewindDraftOut,
  RewindPickOut,
  RewindPlayerOut,
  RewindTotalsOut,
} from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import {
  heldOn,
  LINEUPS,
  loadDrafts,
  loadRewind,
  percent,
  place,
  signed,
  validUsername,
  type LoadedDrafts,
  type LoadedRewind,
  type LoadedSeasons,
  type RewindFetch,
} from "./load";
import { noSeasons, useSeasons } from "./ready";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { KeyForm } from "../site/KeyForm";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";

export interface RewindAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: RewindFetch;
}

const USER_KEY = "ontheclock.rewind.user.v1";

export function RewindApp(props: RewindAppProps): JSX.Element {
  const { storage, fetch, serverUrl } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [user, setUser] = useState(() => {
    const kept = storage.getItem(USER_KEY) ?? "";
    return validUsername(kept) ? kept : "";
  });
  const [drafts, setDrafts] = useState<LoadedDrafts | null>(null);
  const [chosen, setChosen] = useState<RewindDraftOut | null>(null);
  const [attempt, setAttempt] = useState(0);
  const seasons = useSeasons(fetch, serverUrl, token);
  const none = noSeasons(seasons);
  useEffect(() => {
    if (user === "" || seasons === null || seasons.kind === "needs-key" || none) return undefined;
    let live = true;
    setDrafts(null);
    void loadDrafts(fetch, serverUrl, token, user).then((result) => {
      if (live) setDrafts(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, user, attempt, none, seasons]);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const choose = (name: string): void => {
    storage.setItem(USER_KEY, name);
    setChosen(null);
    setUser(name);
    setAttempt((n) => n + 1);
  };
  const signedOut = useSignedOut(token, seasons?.kind === "needs-key");
  if (signedOut) {
    const wrong = seasons?.kind === "needs-key" && seasons.wrongKey;
    return <SignInPage page="rewind" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page="rewind"
        heading="Your past draft"
        line="Replay one of your drafts with Handcuff picking for you."
      />
      {seasons === null && <Loading shape="card">Checking which seasons are ready…</Loading>}
      {chosen === null && <Start seasons={seasons} user={user} onChoose={choose} />}
      {!none && user !== "" && chosen === null && (
        <DraftsBody
          loaded={drafts}
          onKey={useKey}
          onRetry={() => setAttempt((n) => n + 1)}
          onPick={setChosen}
        />
      )}
      {!none && chosen !== null && (
        <PlayerOpener platform="sleeper">
          <RewindPanel
            {...props}
            token={token}
            user={user}
            draft={chosen}
            onKey={useKey}
            onBack={() => setChosen(null)}
          />
        </PlayerOpener>
      )}
      <SiteFooter />
    </div>
  );
}

/** Two drafts side by side, drawn: yours and the advice's, the same picks lined up. */
function SidesArt(): JSX.Element {
  const rows = [
    ["RB", "RB"],
    ["WR", "RB"],
    ["QB", "WR"],
    ["WR", "WR"],
    ["TE", "QB"],
  ] as const;
  return (
    <div class="otw-art" aria-hidden="true">
      <b>You</b>
      <b>Advice</b>
      {rows.flatMap((row, i) =>
        row.map((pos, side) => (
          <i key={`${i}-${side}`} class="ot-hue" data-pos={pos} data-same={row[0] === row[1]}>
            {pos}
          </i>
        )),
      )}
    </div>
  );
}

/** The first card: whose drafts to look up, or that no season can be replayed yet. */
function Start(props: {
  readonly seasons: LoadedSeasons | null;
  readonly user: string;
  readonly onChoose: (user: string) => void;
}): JSX.Element | null {
  const { seasons, user } = props;
  if (seasons === null || seasons.kind === "needs-key") return null;
  if (noSeasons(seasons)) {
    return (
      <Empty
        heading="No past season is ready to replay yet"
        action={{ label: "Practice a draft", href: "/app/practice/" }}
      >
        Your past draft replays here, pick by pick, once a season's results are in.
      </Empty>
    );
  }
  return (
    <section class="ots-card otw-start">
      <UserForm user={user} onChoose={props.onChoose} />
      {user === "" && <SidesArt />}
    </section>
  );
}

function UserForm(props: {
  readonly user: string;
  readonly onChoose: (user: string) => void;
}): JSX.Element {
  const [value, setValue] = useState(props.user);
  const [problem, setProblem] = useState("");
  return (
    <form
      class="otl-form otw-form"
      onSubmit={(event) => {
        event.preventDefault();
        const wrong = usernameProblem(value);
        if (wrong !== null) {
          setProblem(wrong.message);
          return;
        }
        setProblem("");
        props.onChoose(value.trim());
      }}
    >
      <label>
        Sleeper username
        <input
          autocomplete="username"
          autocapitalize="off"
          spellcheck={false}
          maxLength={40}
          value={isSleeperId(value) ? "" : value}
          // People write their name as "@name"; Sleeper's names have no "@".
          onInput={(event) =>
            setValue((event.target as HTMLInputElement).value.replace(/^\s*@/, ""))
          }
        />
      </label>
      <button type="submit" class="ot-btn" data-kind="primary">
        Find my drafts
      </button>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

function DraftsBody(props: {
  readonly loaded: LoadedDrafts | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onPick: (draft: RewindDraftOut) => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Looking for your drafts…</Loading>;
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "problem")
    return <Problem page what="your drafts" message={loaded.message} onRetry={props.onRetry} />;
  if (loaded.drafts.length === 0) {
    return <p class="ots-status">No finished 2025 or 2026 Sleeper drafts for that username.</p>;
  }
  return (
    <section class="ots-card" aria-labelledby="otw-drafts-title">
      <h2 id="otw-drafts-title" class="otw-kicker">
        Your drafts
      </h2>
      <ul class="otw-drafts">
        {loaded.drafts.map((draft) => (
          <li key={draft.draftId}>
            <button
              type="button"
              class="otw-draft"
              disabled={draft.problem !== null}
              aria-describedby={draft.problem === null ? undefined : `otw-why-${draft.draftId}`}
              onClick={() => props.onPick(draft)}
            >
              <b aria-hidden="true">{`’${draft.season.slice(-2)}`}</b>
              <strong>{draftName(draft)}</strong>
              <span>
                {draft.season} · {heldOn(draft.startedAt)}
                {draft.teams !== null && ` · ${draft.teams} teams`}
                {draft.rounds !== null && `, ${draft.rounds} rounds`}
              </span>
            </button>
            {draft.problem !== null && (
              <p class="otw-why" id={`otw-why-${draft.draftId}`}>
                {draft.problem}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function draftName(draft: RewindDraftOut): string {
  if (draft.mock) return "Mock draft";
  return draft.name ?? "League draft";
}

function RewindPanel(props: {
  readonly serverUrl: string;
  readonly fetch: RewindFetch;
  readonly token: string;
  readonly user: string;
  readonly draft: RewindDraftOut;
  readonly onKey: (key: string) => void;
  readonly onBack: () => void;
}): JSX.Element {
  const { fetch, serverUrl, token, user, draft } = props;
  const [loaded, setLoaded] = useState<LoadedRewind | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRewind(fetch, serverUrl, token, draft.draftId, user).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, user, draft, attempt]);
  return (
    <>
      <button type="button" class="otw-back" onClick={props.onBack}>
        ← All my drafts
      </button>
      {loaded === null ? (
        <Loading>
          {`Replaying ${draftName(draft)} with the advice… this takes a few seconds.`}
        </Loading>
      ) : loaded.kind === "needs-key" ? (
        <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />
      ) : loaded.kind === "problem" ? (
        <Problem
          page
          what="this replay"
          message={loaded.message}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      ) : (
        <RewindView rewind={loaded.rewind} title={draftName(draft)} />
      )}
    </>
  );
}

export function RewindView(props: {
  readonly rewind: DraftRewindOut;
  readonly title: string;
}): JSX.Element {
  const { rewind } = props;
  const [lineups, setLineups] = useState("wire");
  const shown = LINEUPS.filter((one) => one.key in rewind.totals);
  const totals = rewind.totals[lineups] ?? rewind.totals[shown[0]?.key ?? "best"];
  return (
    <>
      <section class="ots-card otw-summary" aria-labelledby="otw-summary-title">
        <h2 id="otw-summary-title" class="otw-kicker">
          {props.title}, {rewind.season}: team {rewind.seat} of {rewind.teams}
        </h2>
        {shown.length > 1 && (
          <div class="otl-platforms otw-lineups" role="group" aria-label="How lineups are set">
            {shown.map((one) => (
              <button
                key={one.key}
                type="button"
                aria-pressed={one.key === lineups}
                onClick={() => setLineups(one.key)}
              >
                {one.label}
              </button>
            ))}
          </div>
        )}
        {totals !== undefined && <Headline totals={totals} />}
        <div class="otw-both">
          {totals !== undefined && <Numbers totals={totals} />}
          <EdgeStrip rewind={rewind} />
        </div>
        <details class="otw-fold">
          <summary>How this is figured</summary>
          <Fairness rewind={rewind} />
        </details>
      </section>
      <Picks rewind={rewind} />
    </>
  );
}

function Headline(props: { readonly totals: RewindTotalsOut }): JSX.Element {
  const { totals } = props;
  const better = totals.gain > 0.05;
  const worse = totals.gain < -0.05;
  const tone = better ? "otw-up" : worse ? "otw-down" : "";
  return (
    <p class={`otw-headline ${tone}`}>
      <span class="otw-big">{signed(totals.gainPerWeek)}</span>{" "}
      <span>
        points a week following the advice ({signed(totals.gain, 0)} over {totals.weeks}{" "}
        {totals.weeks === 1 ? "season total" : "weeks"})
      </span>
    </p>
  );
}

function Numbers(props: { readonly totals: RewindTotalsOut }): JSX.Element {
  const { totals } = props;
  const rows: [string, string, string][] = [
    ["Season points", totals.realPoints.toFixed(1), totals.advisedPoints.toFixed(1)],
    ["Place in points", place(totals.realPlace), place(totals.advisedPlace)],
  ];
  if (totals.realWinRate !== null) {
    rows.push(
      ["Weekly wins vs all", percent(totals.realWinRate), percent(totals.advisedWinRate)],
      ["Playoffs", percent(totals.realPlayoffs), percent(totals.advisedPlayoffs)],
      ["Title", percent(totals.realTitle), percent(totals.advisedTitle)],
    );
  }
  return (
    <table class="otl-table otw-numbers">
      <caption class="otw-caption">Your real team beside the advice's team</caption>
      <thead>
        <tr>
          <th scope="col">
            <span class="otw-sr">Measure</span>
          </th>
          <th scope="col">Your draft</th>
          <th scope="col">Advice</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([label, real, advised]) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            <td class="num">{real}</td>
            <td class="num">{advised}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Fairness(props: { readonly rewind: DraftRewindOut }): JSX.Element {
  const { rewind } = props;
  const agreed = rewind.picks.filter((pick) => pick.agreed).length;
  return (
    <ul class="otw-notes">
      <li>
        The advice agreed with {agreed} of your {rewind.picks.length} picks.
      </li>
      <li>
        {rewind.strategy === "advice"
          ? "It used the same odds of who lasts to your next pick as a live draft."
          : `It ran without odds of who lasts to your next pick (${rewind.oddsNote ?? "none available"}).`}
      </li>
      <li>
        Playoff and title chances are over many random schedules against your league's real other
        teams. Best ball knows each week's scores; the other two ways don't.
      </li>
      {rewind.substitutions > 0 && (
        <li>
          {rewind.substitutions} of the other teams' picks were players the advice had already
          taken; they got the next best player at his position instead.
        </li>
      )}
    </ul>
  );
}

/** Every pick as a bar: tall where the advice would have taken a much higher-valued
 * player (as it saw things on draft day), a dot where it agreed. Pointing at one, or
 * focusing it, says who each side took. */
function EdgeStrip(props: { readonly rewind: DraftRewindOut }): JSX.Element {
  const { picks } = props.rewind;
  const [shown, setShown] = useState<number | null>(null);
  const most = Math.max(1, ...picks.map((p) => p.valueGap ?? 0));
  const differed = picks.filter((p) => !p.agreed).length;
  const tipOf = (pick: RewindPickOut): string =>
    pick.agreed
      ? `Pick ${pick.pickNo}: same player, ${pick.real.name}`
      : `Pick ${pick.pickNo}: you took ${pick.real.name}, advice took ${pick.advised.name}${pick.valueGap === null ? "" : ` (edge ${signed(pick.valueGap)})`}`;
  const shownPick = shown === null ? undefined : picks[shown];
  return (
    <div class="otw-strip">
      <p class="otw-strip-head">
        <span class="otw-kicker">Where the advice differed</span>
        <span>
          {differed} of {picks.length} picks
        </span>
      </p>
      <div class="otw-strip-bars" onPointerLeave={() => setShown(null)}>
        {picks.map((pick, index) => (
          <button
            key={pick.pickNo}
            type="button"
            class={`otw-bar ${pick.agreed ? "otw-bar-same" : ""} ${shown === index ? "otw-bar-on" : ""}`}
            aria-label={tipOf(pick)}
            onPointerEnter={() => setShown(index)}
            onFocus={() => setShown(index)}
            onClick={() => setShown(index)}
          >
            <i
              style={{
                height: pick.agreed
                  ? "3px"
                  : `${Math.max(8, ((pick.valueGap ?? 0) / most) * 100)}%`,
              }}
            />
          </button>
        ))}
      </div>
      <p class="otw-strip-read" aria-hidden="true">
        {shownPick === undefined ? "Point at a bar, or tap one." : tipOf(shownPick)}
      </p>
    </div>
  );
}

function Picks(props: { readonly rewind: DraftRewindOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otw-picks-title">
      <h2 id="otw-picks-title" class="otw-kicker">
        Pick by pick
      </h2>
      <details class="otw-fold">
        <summary>What "draft-day edge" means</summary>
        <p class="otw-hint">
          "Draft-day edge" is how much higher the advice scored its player than yours at that pick,
          as it saw things then: what he adds to your team plus what your next picks were expected
          to add. Season points are hindsight: nobody knew them on draft day.
        </p>
      </details>
      <ol class="otw-picks">
        {props.rewind.picks.map((pick) => (
          <PickItem key={pick.pickNo} pick={pick} />
        ))}
      </ol>
    </section>
  );
}

function PickItem(props: { readonly pick: RewindPickOut }): JSX.Element {
  const { pick } = props;
  return (
    <li class={`otw-pick ${pick.agreed ? "otw-same" : ""}`}>
      <p class="otw-when">
        Round {pick.round}, pick {pick.pickNo}
        {pick.agreed ? (
          <span class="otw-tag">Same pick</span>
        ) : (
          <Gap gap={pick.valueGap} listed={pick.real.adviceValue !== null} />
        )}
      </p>
      <div class="otw-sides">
        <PlayerLine who="You took" player={pick.real} />
        {!pick.agreed && <PlayerLine who="Advice took" player={pick.advised} />}
      </div>
    </li>
  );
}

function Gap(props: { readonly gap: number | null; readonly listed: boolean }): JSX.Element {
  if (props.gap === null) {
    return (
      <span class="otw-tag">
        {props.listed ? "Your pick was well down its list" : "Your pick wasn't on its list"}
      </span>
    );
  }
  return <span class="otw-tag otw-edge">Draft-day edge {signed(props.gap)}</span>;
}

/** His picture, as the line draws it without the button. */
function Head({ player }: { readonly player: RewindPlayerOut }): JSX.Element {
  return <PlayerPic player={{ ...player, team: player.nflTeam }} source="sleeper" size="s" />;
}

/** What the replay holds of him, for his view. */
function tapped(player: RewindPlayerOut): TapPlayer {
  const points = player.seasonPoints.toFixed(1);
  return {
    ...player,
    team: player.nflTeam,
    facts: { tiles: [{ name: "Season", value: points, under: "points" }] },
  };
}

function PlayerLine(props: {
  readonly who: string;
  readonly player: RewindPlayerOut;
}): JSX.Element {
  const { player } = props;
  return (
    <div class="otw-player ot-taps">
      <span class="otw-who">{props.who}</span>
      <PlayerCell
        player={{ ...player, team: player.nflTeam }}
        source="sleeper"
        size="s"
        pic={<Tap player={tapped(player)} pic={<Head player={player} />} />}
      />
      <span class="otw-pts">{player.seasonPoints.toFixed(1)} pts</span>
    </div>
  );
}
