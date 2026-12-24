/**
 * The keeper page: say what your league looks like, add the players you may keep with
 * what each costs (a round, or a price in an auction), and see which are worth keeping
 * and the best set together. Read-only: it never touches a league.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { FoundPlayer, KeeperOption, KeeperPlanOut, LeagueReadOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import {
  candidatesFromRead,
  DEFAULT_FORMAT,
  findPlayers,
  formatFromLink,
  formatFromSetup,
  keepersFromLink,
  leagueIdFrom,
  linkNamesFormat,
  loadExtras,
  loadPlan,
  MAX_CANDIDATES,
  costProblem,
  parseCost,
  readLeague,
  requestBody,
  resolveLinked,
  saveExtras,
  type Candidate,
  type Failure,
  type Format,
  type KeeperExtras,
  type KeepersFetch,
} from "./load";
import { LeagueBar } from "../site/LeagueBar";
import { sendLeagueToLeaguePage } from "../site/league-link";
import {
  cleanSetup,
  loadSetup,
  saveSetup,
  setupFromSleeper,
  sizeNote,
  type LeagueSetup,
} from "../site/league-setup";
import { EmptyState, PageTitle } from "../site/PageTitle";
import { PageHeader } from "../site/PageHeader";
import { KeyForm } from "../site/KeyForm";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import { SiteFooter } from "../ui/SiteNav";

export interface KeepersAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  /** The page's query string, for a link from the draft panel. */
  readonly search?: string;
}

/** The league, the keeper rules and the format asked about (the draft panel's link names
 * its own format: used for this visit only, until "Your league" or the rules change). */
function useKeeperFormat(props: KeepersAppProps) {
  const { storage } = props;
  const [setup, setSetup] = useState(() => loadSetup(storage));
  const [extras, setExtras] = useState(() => loadExtras(storage));
  const [linked, setLinked] = useState<Format | null>(() =>
    linkNamesFormat(props.search ?? "")
      ? formatFromLink(props.search ?? "", formatFromSetup(setup, extras))
      : null,
  );
  return {
    setup,
    extras,
    linked,
    format: linked ?? formatFromSetup(setup, extras),
    changeSetup: (next: LeagueSetup): void => {
      setLinked(null);
      setSetup(next);
    },
    /** A different key may have cleared what was saved: take what is saved now. */
    reload: (): void => {
      setLinked(null);
      setSetup(loadSetup(storage));
      setExtras(loadExtras(storage));
    },
    changeExtras: (next: KeeperExtras): void => {
      saveExtras(storage, next);
      setLinked(null);
      setExtras(next);
    },
  };
}

export function KeepersApp(props: KeepersAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const { setup, extras, linked, format, changeSetup, changeExtras, reload } =
    useKeeperFormat(props);
  const [candidates, setCandidates] = useState<readonly Candidate[]>([]);
  const [needsKey, setNeedsKey] = useState<Failure | null>(null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    reload();
    setToken(key);
    setNeedsKey(null);
  };
  useLinkedKeepers(props, token, setCandidates);
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page="keepers" heading={null} />
        <PageTitle line="For leagues where you keep players from last season.">Keepers</PageTitle>
        <LeagueBar
          setup={setup}
          onChange={changeSetup}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
          {...(linked === null
            ? {}
            : {
                note: "This visit uses the draft's own settings from the link. Change anything here to use your league instead.",
              })}
        />
        <div class="otk-two">
          <Candidates
            {...props}
            token={token}
            format={format}
            candidates={candidates}
            onChange={setCandidates}
            onKeyProblem={setNeedsKey}
          />
          <div class="otk-side">
            {needsKey?.kind === "needs-key" && (
              <KeyForm wrongKey={needsKey.wrongKey} onKey={useKey} />
            )}
            <Compare
              {...props}
              token={token}
              format={format}
              candidates={candidates}
              onKeyProblem={setNeedsKey}
            />
          </div>
          <div class="otk-more">
            <KeeperRules format={format} extras={extras} onChange={changeExtras} />
            <LeagueLoad
              {...props}
              token={token}
              setup={setup}
              extras={extras}
              onSetup={(next, nextExtras) => {
                saveSetup(storage, next);
                sendLeagueToLeaguePage(storage);
                changeSetup(next);
                changeExtras(nextExtras);
              }}
              onRead={setCandidates}
              onKeyProblem={setNeedsKey}
            />
            <WhatItMeans />
          </div>
        </div>
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

/** What a keeper is worth, in words. */
function WhatItMeans(): JSX.Element {
  return (
    <details class="ots-card otk-fold">
      <summary>Which players are worth keeping?</summary>
      <p>
        Each keeper costs a pick (or money). A keeper is worth it by what he brings over the best
        player you could have taken with that pick, counting who is likely to still be there.
        Players you keep together are weighed together: two quarterbacks fill one starting spot.
      </p>
    </details>
  );
}

function NumberField(props: {
  readonly label: string;
  readonly hint?: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly onChange: (value: number) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      {props.hint !== undefined && <small class="otk-hint">{props.hint}</small>}
      <input
        type="number"
        inputMode="numeric"
        min={props.min}
        max={props.max}
        value={props.value === 0 ? "" : props.value}
        onChange={(event) => {
          const n = Number((event.target as HTMLInputElement).value);
          if (Number.isInteger(n) && n >= props.min && n <= props.max) props.onChange(n);
        }}
      />
    </label>
  );
}

function Pick<T extends string>(props: {
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onChange: (value: T) => void;
}): JSX.Element {
  return (
    <label class="otl-pick">
      {props.label}
      <select
        value={props.value}
        onChange={(event) => props.onChange((event.target as HTMLSelectElement).value as T)}
      >
        {props.options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

/** What only keeper leagues ask: how many may be kept, and how a draft orders its rounds.
 * The rest of the league (teams, scoring, lineup, spot, snake or auction) is in the bar. */
function KeeperRules(props: {
  readonly format: Format;
  readonly extras: KeeperExtras;
  readonly onChange: (next: KeeperExtras) => void;
}): JSX.Element {
  const { format, extras, onChange } = props;
  const set = (patch: Partial<KeeperExtras>): void => onChange({ ...extras, ...patch });
  const auction = format.draftType === "auction";
  return (
    <details class="ots-card otk-fold otk-format">
      <summary>Keeper rules</summary>
      <div class="otk-grid">
        <NumberField
          label="Most keepers"
          value={format.maxKeepers}
          min={1}
          max={6}
          onChange={(maxKeepers) => set({ maxKeepers })}
        />
        {!auction && (
          <Pick
            label="Round order"
            value={extras.linear ? "linear" : "snake"}
            options={[
              ["snake", "Snake (keepers cost a round)"],
              ["linear", "Linear (same order every round)"],
            ]}
            onChange={(order) => set({ linear: order === "linear" })}
          />
        )}
        {format.draftType === "snake" && (
          <NumberField
            label="Reversal round"
            hint="blank if none"
            value={format.reversalRound}
            min={1}
            max={40}
            onChange={(reversalRound) => set({ reversalRound })}
          />
        )}
      </div>
    </details>
  );
}

const SEE_TIERS = [{ label: "See the tier list", href: "/app/board/" }] as const;

/** A player of the compared list, as the player view shows him: what the comparison found,
 * once there is one. */
function tapped(option: KeeperOption): TapPlayer {
  return {
    ...option,
    team: option.nflTeam,
    facts: {
      tiles: [
        { name: "Projected", value: option.points.toFixed(0), under: "points" },
        { name: "Value", value: option.value.toFixed(0) },
      ],
      ways: SEE_TIERS,
    },
  };
}

function Candidates(
  props: KeepersAppProps & {
    readonly token: string;
    readonly format: Format;
    readonly candidates: readonly Candidate[];
    readonly onChange: (next: readonly Candidate[]) => void;
    readonly onKeyProblem: (failure: Failure | null) => void;
  },
): JSX.Element {
  const { format, candidates, onChange } = props;
  const snake = format.draftType !== "auction";
  const setCost = (id: string, cost: string): void =>
    onChange(candidates.map((c) => (c.playerId === id ? { ...c, cost } : c)));
  return (
    <section class="ots-card" aria-labelledby="otk-players">
      <h2 id="otk-players">Players you may keep</h2>
      {candidates.length > 0 && (
        <ul class="otk-list">
          {candidates.map((c) => (
            <li key={c.playerId} style={{ "--team": teamWash(c.team) }}>
              <PlayerCell
                source="sleeper"
                player={c}
                class="ot-taps"
                pic={
                  <Tap
                    player={{
                      ...c,
                      facts: {
                        tiles: [],
                        ways: SEE_TIERS,
                        note: "Compare your keepers to see his numbers here.",
                      },
                    }}
                    pic={<PlayerPic source="sleeper" player={c} />}
                  />
                }
              />
              <label>
                {snake ? "Costs round" : "Costs $"}
                <input
                  inputMode="numeric"
                  maxLength={4}
                  value={c.cost}
                  aria-invalid={parseCost(c.cost, format.draftType) === null}
                  onInput={(event) => setCost(c.playerId, (event.target as HTMLInputElement).value)}
                />
              </label>
              <button
                type="button"
                class="otk-remove"
                title="Remove"
                aria-label={`Remove ${c.name}`}
                onClick={() => onChange(candidates.filter((x) => x.playerId !== c.playerId))}
              >
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {candidates.length < MAX_CANDIDATES ? (
        <Search
          {...props}
          onAdd={(found) => {
            if (candidates.some((c) => c.playerId === found.playerId)) return;
            onChange([...candidates, { ...found, cost: "" }]);
          }}
        />
      ) : (
        <p class="otl-note">That is the most the page compares ({MAX_CANDIDATES}).</p>
      )}
    </section>
  );
}

type Found = { readonly players: readonly FoundPlayer[] } | { readonly problem: string } | null;

function Search(
  props: KeepersAppProps & {
    readonly token: string;
    readonly onKeyProblem: (failure: Failure | null) => void;
    readonly onAdd: (found: FoundPlayer) => void;
  },
): JSX.Element {
  const { serverUrl, fetch, token } = props;
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found>(null);
  const latest = useRef(0);
  useEffect(() => {
    if (text.trim().length < 2) {
      setFound(null);
      return undefined;
    }
    const mine = ++latest.current;
    const timer = setTimeout(() => {
      void findPlayers(fetch, serverUrl, token, text).then((result) => {
        if (mine !== latest.current) return;
        if (result.kind === "ok") {
          setFound({ players: result.value });
          props.onKeyProblem(null);
        } else if (result.kind === "needs-key") {
          props.onKeyProblem(result);
        } else {
          setFound({ problem: result.message });
        }
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [text, fetch, serverUrl, token]);
  return (
    <div class="otk-search">
      <label>
        Add a player (type a name)
        <input
          type="search"
          autocomplete="off"
          maxLength={40}
          value={text}
          onInput={(event) => setText((event.target as HTMLInputElement).value)}
        />
      </label>
      {found !== null && "problem" in found && (
        <p class="otd-problem" role="alert">
          {found.problem}
        </p>
      )}
      {found !== null && "players" in found && found.players.length === 0 && (
        <p class="otl-note">Nobody by that name.</p>
      )}
      {found !== null && "players" in found && found.players.length > 0 && (
        <ul class="otk-found">
          {found.players.map((p) => (
            <li key={p.playerId}>
              <button
                type="button"
                onClick={() => {
                  props.onAdd(p);
                  setText("");
                  setFound(null);
                }}
              >
                <PlayerCell source="sleeper" player={p} />
                <span class="otk-plus" aria-hidden="true">
                  +
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

type Result =
  | { readonly state: "idle" }
  | { readonly state: "working" }
  | { readonly state: "ok"; readonly plan: KeeperPlanOut; readonly snake: boolean }
  | { readonly state: "problem"; readonly message: string };

function Compare(
  props: KeepersAppProps & {
    readonly token: string;
    readonly format: Format;
    readonly candidates: readonly Candidate[];
    readonly onKeyProblem: (failure: Failure | null) => void;
  },
): JSX.Element {
  const { serverUrl, fetch, token, format, candidates } = props;
  const body = requestBody(format, candidates);
  // An answer belongs to the question it was asked for: a change hides it, and only the
  // newest request is ever shown.
  const question = JSON.stringify(body);
  const [asked, setAsked] = useState<{ readonly question: string; readonly result: Result }>();
  const result: Result = asked?.question === question ? asked.result : { state: "idle" };
  const latest = useRef(0);
  const run = (): void => {
    if (body === null) return;
    const mine = ++latest.current;
    const setResult = (next: Result): void => setAsked({ question, result: next });
    setResult({ state: "working" });
    void loadPlan(fetch, serverUrl, token, body).then((loaded) => {
      if (mine !== latest.current) return;
      if (loaded.kind === "ok") {
        props.onKeyProblem(null);
        setResult({ state: "ok", plan: loaded.value, snake: format.draftType !== "auction" });
      } else if (loaded.kind === "needs-key") {
        props.onKeyProblem(loaded);
        setResult({ state: "idle" });
      } else {
        setResult({ state: "problem", message: loaded.message });
      }
    });
  };
  return (
    <section class="ots-card" aria-labelledby="otk-result" aria-live="polite">
      <h2 id="otk-result">Which to keep</h2>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        disabled={body === null}
        onClick={run}
      >
        {result.state === "working" ? "Working it out…" : "Compare my keepers"}
      </button>
      {body === null && (
        <EmptyState>
          <p>
            {candidates.length === 0
              ? `Add at least one player and give each a ${
                  format.draftType === "auction" ? "price in dollars" : "round (1 to 40)"
                }.`
              : costProblem(format, candidates)}
          </p>
        </EmptyState>
      )}
      {result.state === "problem" && (
        <p class="otd-problem" role="alert">
          {result.message}
        </p>
      )}
      {result.state === "ok" && <PlanView plan={result.plan} snake={result.snake} />}
    </section>
  );
}

export function nameOf(plan: KeeperPlanOut, id: string): string {
  return plan.options.find((o) => o.playerId === id)?.name ?? id;
}

export function signed(n: number, digits = 0): string {
  const text = Math.abs(n).toFixed(digits);
  return n > 0 ? `+${text}` : n < 0 ? `−${text}` : text;
}

function PlanView(props: { readonly plan: KeeperPlanOut; readonly snake: boolean }): JSX.Element {
  const { plan, snake } = props;
  const unit = snake ? "points" : "dollars";
  const kept = plan.best.players.map((id) => nameOf(plan, id));
  const most = Math.max(1, ...plan.options.map((o) => Math.abs(o.surplus)));
  return (
    <>
      <KeptCards plan={plan} snake={snake} />
      <p class="otk-verdict">
        {kept.length === 0 ? (
          <>Keep nobody: none of these is worth the {snake ? "pick" : "money"} it costs.</>
        ) : (
          <>
            Keep <strong>{kept.join(", ")}</strong>: worth about{" "}
            <strong>{signed(plan.best.gain)}</strong> {unit} over{" "}
            {snake ? "the picks" : "the price"} they cost.
          </>
        )}
      </p>
      {plan.others.length > 0 && (
        <p class="otl-note">
          Next best:{" "}
          {plan.others
            .map(
              (s) => `${s.players.map((id) => nameOf(plan, id)).join(" + ")} (${signed(s.gain)})`,
            )
            .join("; ")}
        </p>
      )}
      <table class="otl-table otk-table">
        <caption class="otk-caption">Each player by his surplus (best first)</caption>
        <thead>
          <tr>
            <th scope="col">Player</th>
            <th scope="col">{snake ? "Round" : "Price"}</th>
            <th scope="col" class="num">
              Surplus
            </th>
            <th scope="col" class="num">
              {snake ? "Chance still there" : "Room pays"}
            </th>
            <th scope="col">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {plan.options.map((o) => (
            <Row key={o.playerId} option={o} snake={snake} most={most} />
          ))}
        </tbody>
      </table>
      {plan.leftOut.length > 0 && <p class="otl-note">Not compared: {plan.leftOut.join("; ")}.</p>}
      <p class="otl-note">{notes(plan, snake)}</p>
    </>
  );
}

/** The players to keep as cards on their team's color, with what each brings. */
function KeptCards(props: {
  readonly plan: KeeperPlanOut;
  readonly snake: boolean;
}): JSX.Element | null {
  const { plan, snake } = props;
  const kept = plan.options.filter((o) => plan.best.players.includes(o.playerId));
  if (kept.length === 0) return null;
  return (
    <ul class="otk-kept" aria-label="Players to keep">
      {kept.map((o) => (
        <li key={o.playerId} class="ot-taps" style={{ "--team": teamWash(o.nflTeam) }}>
          <Tap
            player={tapped(o)}
            pic={<PlayerPic source="sleeper" player={{ ...o, team: o.nflTeam }} size="l" />}
          />
          <span class="otk-kept-who">
            <strong>{o.name}</strong>
            <span>{snake ? `Costs round ${o.round}` : `Costs $${o.price}`}</span>
          </span>
          <span class="otk-kept-gain">
            {signed(o.surplus, snake ? 0 : 1)}
            <small>{snake ? "points" : "dollars"}</small>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Row(props: {
  readonly option: KeeperOption;
  readonly snake: boolean;
  /** The largest surplus of the list, for the bar's scale. */
  readonly most: number;
}): JSX.Element {
  const { option: o, snake } = props;
  return (
    <tr>
      <th scope="row">
        <PlayerCell
          source="sleeper"
          player={{ ...o, team: o.nflTeam }}
          size="s"
          class="ot-taps"
          pic={
            <Tap
              player={tapped(o)}
              pic={<PlayerPic source="sleeper" player={{ ...o, team: o.nflTeam }} size="s" />}
            />
          }
        />
      </th>
      <td>
        {snake ? (
          <>
            {o.round} <small>(pick {o.pickNo})</small>
          </>
        ) : (
          `$${o.price}`
        )}
      </td>
      <td class="num">
        {signed(o.surplus, snake ? 0 : 1)}
        <span class="otk-bar" data-below={o.surplus < 0} aria-hidden="true">
          <i style={{ width: `${Math.max(3, (Math.abs(o.surplus) / props.most) * 100)}%` }} />
        </span>
      </td>
      <td class="num">
        {snake ? `${Math.round((o.chanceThere ?? 0) * 100)}%` : `$${o.alternative.toFixed(0)}`}
      </td>
      <td>{o.keep ? <strong class="otk-keep">Keep</strong> : verdict(o)}</td>
    </tr>
  );
}

export function verdict(o: KeeperOption): string {
  if (o.surplus <= 0) return "Not worth it";
  return "Good, but not with the rest";
}

function notes(plan: KeeperPlanOut, snake: boolean): string {
  const base = `${plan.season} projections${plan.source !== null ? ` from ${plan.source}` : ""}${
    plan.research ? " with our research applied" : ""
  }${
    plan.standsInFor !== null
      ? ` (the ${plan.season} season stands in: ${
          plan.unread ? "newer projections could not be read" : "next season is not projected yet"
        })`
      : ""
  }.`;
  return snake
    ? `Surplus is in season points: what he adds to your lineup, less what that pick is worth. A pick's worth is the best player you could expect to still be there, from how far players really go from their ADP (fitted on 7,900 past Sleeper drafts), counted for what such a pick really adds to a finished team (measured by replaying real keeper drafts). Without a draft spot, the middle of the round is used. ${base}`
    : `Surplus is in dollars: what a room would pay for him, less his keeper price. ${base}`;
}

/** Keepers the draft panel's link names: looked up and listed once, on opening. */
function useLinkedKeepers(
  props: KeepersAppProps,
  token: string,
  set: (candidates: readonly Candidate[]) => void,
): void {
  const { fetch, serverUrl, search } = props;
  useEffect(() => {
    const linked = keepersFromLink(search ?? "");
    if (linked.length === 0) return;
    void resolveLinked(linked, (name) => findPlayers(fetch, serverUrl, token, name)).then(
      (found) => {
        if (found.length > 0) set(found);
      },
    );
    // Only on opening: the link doesn't change.
  }, []);
}

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";

/** Read your keepers from a Sleeper league: its players and their costs, and (as it is
 * read) the league itself into "Your league". */
function LeagueLoad(
  props: KeepersAppProps & {
    readonly token: string;
    readonly setup: LeagueSetup;
    readonly extras: KeeperExtras;
    readonly onSetup: (setup: LeagueSetup, extras: KeeperExtras) => void;
    readonly onRead: (candidates: readonly Candidate[]) => void;
    readonly onKeyProblem: (failure: Failure | null) => void;
  },
): JSX.Element {
  const { fetch, serverUrl, token, storage, setup } = props;
  // The box follows the league named in "Your league" until the person types in it.
  const [typed, setLeague] = useState<string | null>(null);
  const league = typed ?? (setup.source.kind === "sleeper" ? setup.source.id : "");
  const [user, setUser] = useState(() => savedUser(storage));
  const [earlier, setEarlier] = useState(0);
  const [said, setSaid] = useState<{ text: string; problem: boolean } | null>(null);
  const id = leagueIdFrom(league);
  const run = (): void => {
    if (id === null || user.trim() === "") return;
    try {
      storage.setItem(USER_KEY, user.trim());
    } catch {
      // The username is only a convenience.
    }
    setSaid({ text: "Reading your league…", problem: false });
    void readLeague(fetch, serverUrl, token, id, user, earlier).then((loaded) => {
      if (loaded.kind === "needs-key") {
        props.onKeyProblem(loaded);
        setSaid(null);
      } else if (loaded.kind === "problem") {
        setSaid({ text: loaded.message, problem: true });
      } else {
        const l = loaded.value.league;
        props.onSetup(...setupAfterRead(l, id, props.setup, props.extras));
        const candidates = candidatesFromRead(loaded.value);
        props.onRead(candidates);
        setSaid({
          text: `${sizeNote(l.teams)}${readSummary(loaded.value, candidates)}`,
          problem: false,
        });
      }
    });
  };
  return (
    <details class="ots-card otk-fold otk-format" open={said !== null}>
      <summary>Read my keepers from Sleeper</summary>
      <div class="otk-grid">
        <TextField label="League link or id" value={league} max={200} onChange={setLeague} />
        <TextField label="Your Sleeper username" value={user} max={40} onChange={setUser} />
        <NumberField
          label="Keepers cost rounds earlier"
          value={earlier}
          min={0}
          max={5}
          onChange={setEarlier}
        />
      </div>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        disabled={id === null || user === ""}
        onClick={run}
      >
        Read my league
      </button>
      {said !== null && (
        <p
          class={said.problem ? "otd-problem" : "otl-note"}
          role={said.problem ? "alert" : undefined}
        >
          {said.text}
        </p>
      )}
    </details>
  );
}

/** The league and keeper rules a Sleeper read gives, over what is set now. */
function setupAfterRead(
  l: LeagueReadOut["league"],
  id: string,
  setup: LeagueSetup,
  extras: KeeperExtras,
): [LeagueSetup, KeeperExtras] {
  return [
    cleanSetup({ ...setup, ...setupFromSleeper(l, id) }, setup),
    {
      maxKeepers: l.maxKeepers ?? extras.maxKeepers,
      reversalRound: l.reversalRound,
      linear: l.draftType === "linear",
    },
  ];
}

function savedUser(storage: TextStore): string {
  try {
    return storage.getItem(USER_KEY) ?? "";
  } catch {
    return "";
  }
}

function TextField(props: {
  readonly label: string;
  readonly value: string;
  readonly max: number;
  readonly onChange: (value: string) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <input
        autocomplete="off"
        maxLength={props.max}
        value={props.value}
        onInput={(event) => props.onChange((event.target as HTMLInputElement).value)}
      />
    </label>
  );
}

export function readSummary(read: LeagueReadOut, candidates: readonly Candidate[]): string {
  const blank = candidates.filter((c) => c.cost === "").length;
  const from =
    read.costSeason === null
      ? "No finished draft was found for this league, so fill in each cost."
      : `Costs are from the ${read.costSeason} draft${
          read.roundsEarlier > 0 ? `, ${read.roundsEarlier} round(s) earlier` : ""
        }: change any your league prices differently.`;
  const undrafted =
    blank > 0 && read.costSeason !== null
      ? ` ${blank} weren't drafted then (waiver pickups): give them your league's cost.`
      : "";
  return `Read ${candidates.length} of your players. ${from}${undrafted}`;
}

export { DEFAULT_FORMAT };
