/**
 * Steals and busts (`/app/season-values/`, issue #2183): who gave more or less than his usual
 * pick in the season just played. Public player numbers only: no league is read, and the
 * scoring and league size are the person's saved ones until they choose others.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardFetch, Result } from "../board/load";
import type { SeasonValueOut, SeasonValuesOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { PlayerOpener, Tap, type Facts } from "../player/Tap";
import { oneOf, record, upTo, useKept, yesNo } from "../site/keep-choice";
import { loadSetupWithLeague } from "../site/league-link";
import { PicksCredit } from "../site/PicksCredit";
import { PageHeader } from "../site/PageHeader";
import { EmptyState } from "../site/PageTitle";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { loadSeasonValues, type Scoring } from "./load";
import {
  figure,
  listed,
  POSITIONS,
  roundsOf,
  rowWords,
  TABS,
  type Position,
  type Shown,
  type Tab,
} from "./model";
import { SavePicture } from "./SavePicture";

export interface SeasonValuesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
}

/** Rows drawn before "Show all". */
export const FIRST = 25;
const FIRST_SHOWN: Shown = { tab: "steals", position: "all", round: 0 };
const AT_TAB = oneOf(...TABS.map((t) => t.id));
const AT_POSITION = oneOf<Position>("all", ...POSITIONS);
const AT_ROUND = upTo(30);

function keptShown(value: unknown): Shown | undefined {
  const tab = AT_TAB(record(value)?.tab);
  const position = AT_POSITION(record(value)?.position);
  const round = AT_ROUND(record(value)?.round);
  return tab === undefined || position === undefined || round === undefined
    ? undefined
    : { tab, position, round };
}
const SIZES = [8, 10, 12, 14] as const;
const SCORINGS: readonly (readonly [Scoring, string])[] = [
  ["ppr", "PPR"],
  ["half", "Half PPR"],
  ["std", "Standard"],
];

interface Settings {
  readonly scoring: Scoring;
  readonly teams: number;
}

function saved(storage: TextStore): Settings {
  const setup = loadSetupWithLeague(storage);
  const near = SIZES.reduce((a, b) =>
    Math.abs(b - setup.teams) < Math.abs(a - setup.teams) ? b : a,
  );
  return { scoring: setup.scoring, teams: near };
}

function useValues(
  props: SeasonValuesAppProps,
  token: string,
  settings: Settings,
  attempt: number,
): Result<SeasonValuesOut> | null {
  const { serverUrl, fetch } = props;
  const [found, setFound] = useState<Result<SeasonValuesOut> | null>(null);
  useEffect(() => {
    let live = true;
    setFound(null);
    void loadSeasonValues(fetch, serverUrl, token, settings.scoring, settings.teams).then(
      (result) => {
        if (live) setFound(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, settings.scoring, settings.teams, attempt]);
  return found;
}

export function SeasonValuesApp(props: SeasonValuesAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [settings, setSettings] = useState(() => saved(storage));
  const [attempt, setAttempt] = useState(0);
  const values = useValues(props, token, settings, attempt);
  const signedOut = useSignedOut(token, values?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = values?.kind === "needs-key" && values.wrongKey;
    return <SignInPage page="season-values" wrongKey={wrong} onKey={useKey} />;
  }
  const season = values?.kind === "ok" ? `, ${values.value.season}` : "";
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader
            page="season-values"
            heading={`Steals and busts${season}`}
            line="Who gave more or less than his usual pick."
          />
          <Choices settings={settings} onSettings={setSettings} />
          {values === null && <Loading shape="rows">Adding up the season…</Loading>}
          {values?.kind === "problem" && (
            <Problem
              page
              what="the season"
              message={values.message}
              onRetry={() => setAttempt((n) => n + 1)}
            />
          )}
          {values?.kind === "ok" && <Season values={values.value} />}
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

function Choices(props: {
  readonly settings: Settings;
  readonly onSettings: (settings: Settings) => void;
}): JSX.Element {
  const { settings } = props;
  return (
    <div class="ots-values-choices">
      <label>
        Scoring
        <select
          value={settings.scoring}
          onChange={(e) =>
            props.onSettings({ ...settings, scoring: e.currentTarget.value as Scoring })
          }
        >
          {SCORINGS.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Teams
        <select
          value={String(settings.teams)}
          onChange={(e) => props.onSettings({ ...settings, teams: Number(e.currentTarget.value) })}
        >
          {SIZES.map((n) => (
            <option key={n} value={String(n)}>
              {n}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function Season({ values }: { readonly values: SeasonValuesOut }): JSX.Element {
  const [shown, setShown] = useKept("values.shown", keptShown, FIRST_SHOWN);
  const [all, setAll] = useKept("values.all", yesNo, false);
  const change = (next: Partial<Shown>): void => {
    setShown({ ...shown, ...next });
    setAll(false);
  };
  if (values.weeks === 0 || values.players.length === 0) {
    return (
      <EmptyState>
        <p>No weeks of this season have been played yet.</p>
      </EmptyState>
    );
  }
  const rows = listed(values.players, shown);
  return (
    <>
      <TabRow tab={shown.tab} onTab={(tab) => change({ tab })} />
      <Filters values={values} shown={shown} onChange={change} />
      {rows.length === 0 ? (
        <EmptyState>
          <p>Nobody here. Try another position or round.</p>
        </EmptyState>
      ) : (
        <ol class="ots-card ots-values-list">
          {rows.slice(0, all ? rows.length : FIRST).map((player) => (
            <Row key={player.playerId} player={player} />
          ))}
        </ol>
      )}
      {!all && rows.length > FIRST && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {rows.length}
        </button>
      )}
      {rows.length > 0 && <SavePicture values={values} shown={shown} players={rows.slice(0, 5)} />}
      <About values={values} />
    </>
  );
}

function TabRow(props: { readonly tab: Tab; readonly onTab: (tab: Tab) => void }): JSX.Element {
  return (
    <div class="otl-platforms ots-values-tabs" role="group" aria-label="List">
      {TABS.map((t) => (
        <button
          key={t.id}
          type="button"
          aria-pressed={props.tab === t.id}
          onClick={() => props.onTab(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

function Filters(props: {
  readonly values: SeasonValuesOut;
  readonly shown: Shown;
  readonly onChange: (next: Partial<Shown>) => void;
}): JSX.Element {
  const { shown } = props;
  return (
    <div class="ots-values-filters">
      <div class="ot-chips" role="group" aria-label="Position">
        {(["all", ...POSITIONS] as readonly Position[]).map((p) => (
          <button
            key={p}
            type="button"
            class="ots-values-chip"
            aria-pressed={shown.position === p}
            onClick={() => props.onChange({ position: p })}
          >
            {p === "all" ? "All" : p}
          </button>
        ))}
      </div>
      {shown.tab !== "undrafted" && (
        <label>
          Round
          <select
            value={String(shown.round)}
            onChange={(e) => props.onChange({ round: Number(e.currentTarget.value) })}
          >
            <option value="0">Every round</option>
            {roundsOf(props.values.players).map((n) => (
              <option key={n} value={String(n)}>
                {n}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}

function facts(player: SeasonValueOut): Facts {
  return {
    tiles: [
      ...(player.pick === null ? [] : [{ name: "Avg pick", value: player.pick.toFixed(0) }]),
      { name: "Points", value: player.points.toFixed(0) },
      { name: "Missed", value: String(player.missed), under: "games" },
    ],
  };
}

function Row({ player }: { readonly player: SeasonValueOut }): JSX.Element {
  return (
    <li class="ots-values-row ot-taps">
      <Tap player={{ ...player, facts: facts(player) }} />
      <span class="ots-values-who">
        <strong>{player.name}</strong>
        <span class="ots-values-meta">
          <span class="ot-pos" data-pos={player.position}>
            {player.position}
          </span>
          {player.team !== null && <span>{player.team}</span>}
        </span>
        <span class="ots-values-words">{rowWords(player)}</span>
      </span>
      <span class="ots-values-figure" data-way={player.over < 0 ? "down" : "up"}>
        <span aria-hidden="true">{figure(player)}</span>
      </span>
    </li>
  );
}

function About({ values }: { readonly values: SeasonValuesOut }): JSX.Element {
  const read = new Date(`${values.readOn}T12:00:00`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
  });
  return (
    <>
      <PicksCredit from={values.picksFrom} class="ots-meaning" />
      <details class="otb-about ots-about">
        <summary>About these numbers</summary>
        <p>
          Points are from weeks 1 to {values.weeks}. Week 18 is never counted. They count above the
          best player at the position that no team needed, so quarterbacks don't crowd the list.
        </p>
        <p>
          A pick "gives" what the players picked around it gave. Average picks are from{" "}
          {values.picksFrom === "ffc" ? "Fantasy Football Calculator's" : "Sleeper's"}{" "}
          {values.season} list for drafts with one quarterback, as it read on {read}. The list may
          have moved a little since the drafts.
        </p>
        <p>This says what happened. It doesn't say who to draft next year.</p>
      </details>
    </>
  );
}
