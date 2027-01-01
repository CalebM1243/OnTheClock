/**
 * The keeper page: say what your league looks like, add the players you may keep with
 * what each costs (a round, or a price in an auction), and see which are worth keeping
 * and the best set together. Read-only: it never touches a league.
 */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { FoundPlayer, KeeperOption, KeeperPlanOut } from "../core/api.gen";
import { sourceName } from "../core/words";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { saveMine } from "../site/keepers-mine";
import { findPlayers, type Failure, type KeepersFetch } from "./ask";
import {
  DEFAULT_FORMAT,
  formatFromLink,
  formatFromSetup,
  keepersFromLink,
  linkNamesFormat,
  loadExtras,
  loadPlan,
  MAX_CANDIDATES,
  costProblem,
  parseCost,
  requestBody,
  resolveLinked,
  saveExtras,
  type Candidate,
  type Format,
  type KeeperExtras,
} from "./load";
import { NumberField } from "./fields";
import { Others } from "./Others";
import { FillIn, LeagueLoad, useLeagueReader } from "./FillIn";
import { LeagueBar } from "../site/LeagueBar";
import { Empty } from "../site/Empty";
import { kindKeyOf, rememberAnyway, rememberWorkedOut } from "../site/league-kind";
import { keepsNobody } from "./known-league";
import { loadSetup, type LeagueSetup } from "../site/league-setup";
import { EmptyState } from "../site/PageTitle";
import { PageHeader } from "../site/PageHeader";
import { Skeleton } from "../site/Skeleton";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import { SiteFooter } from "../ui/SiteNav";

const LINE = "For leagues where you keep players from last season.";

export interface KeepersAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  /** The page's query string, for a link from the draft panel. */
  readonly search?: string;
  /** The page's address after "#": "#fill" reads the person's players on opening. */
  readonly hash?: string;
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
  const changeExtras = (next: KeeperExtras): void => {
    saveExtras(storage, next);
    setLinked(null);
    setExtras(next);
  };
  const changeSetup = (next: LeagueSetup): void => {
    setLinked(null);
    setSetup(next);
  };
  return {
    setup,
    extras,
    linked,
    format: linked ?? formatFromSetup(setup, extras),
    changeSetup,
    changeExtras,
    /** Both at once: a league read gives them together. */
    changeBoth: (next: LeagueSetup, nextExtras: KeeperExtras): void => {
      changeSetup(next);
      changeExtras(nextExtras);
    },
    /** A different key may have cleared what was saved: take what is saved now. */
    reload: (): void => {
      setLinked(null);
      setSetup(loadSetup(storage));
      setExtras(loadExtras(storage));
    },
  };
}

const LINK_NOTE =
  "This visit uses the draft's own settings from the link. Change anything here to use your league instead.";

export function KeepersApp(props: KeepersAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const { setup, extras, linked, format, changeSetup, changeExtras, changeBoth, reload } =
    useKeeperFormat(props);
  const { candidates, setCandidates, fill, filled } = useCandidates();
  const [needsKey, setNeedsKey] = useState<Failure | null>(null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    reload();
    setToken(key);
    setNeedsKey(null);
  };
  useLinkedKeepers(props, token, filled);
  const reader = useLeagueReader({
    ...props,
    token,
    setup,
    extras,
    candidates,
    onSetup: changeBoth,
    onLeague: changeSetup,
    onCandidates: filled,
    onKeyProblem: setNeedsKey,
  });
  const filling = { storage, setup, reader, empty: candidates.length === 0 };
  const { fresh, choose, anyway, onChoose } = useNobody(storage, setup, props.search);
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page="keepers" heading="Keepers" line={LINE} />
        <SignInRanOut />
        <LeagueBar
          setup={setup}
          onChange={reader.leave}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
          choose={choose}
          {...(linked === null ? {} : { note: LINK_NOTE })}
        />
        {fresh !== null ? (
          <NobodyKept {...fresh} onAnyway={() => anyway(fresh.id)} onChoose={onChoose} />
        ) : (
          <KeeperForm
            {...props}
            token={token}
            format={format}
            extras={extras}
            candidates={candidates}
            fill={fill}
            onFilled={filled}
            filling={filling}
            needsKey={needsKey}
            onKey={useKey}
            onCandidates={setCandidates}
            onExtras={changeExtras}
            onKeyProblem={setNeedsKey}
          />
        )}
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

/** The players to compare, and how often a league or a link has filled them in: each fill
 * is worked out at once; what the person adds by hand waits for the button. */
function useCandidates() {
  const [candidates, setCandidates] = useState<readonly Candidate[]>([]);
  const [fill, setFill] = useState(0);
  const filled = (next: readonly Candidate[]): void => {
    setCandidates(next);
    // Emptied (the league was left): what comes next is typed by hand.
    setFill((n) => (next.length === 0 ? 0 : n + 1));
  };
  return { candidates, setCandidates, fill, filled };
}

/** The "keeps nobody" block: which league it is for, and what its two buttons do. */
function useNobody(storage: TextStore, setup: LeagueSetup, search: string | undefined) {
  const [choose, setChoose] = useState(0);
  const [, setAsked] = useState(0);
  // A link that brings keepers with it was followed on purpose: show the page.
  const fresh = keepersFromLink(search ?? "").length === 0 ? keepsNobody(storage, setup) : null;
  return {
    fresh,
    choose,
    anyway: (id: string): void => {
      rememberAnyway(storage, id);
      setAsked((n) => n + 1);
      // The pressed button goes away: on to the form that takes its place.
      setTimeout(() => document.getElementById("otk-players")?.focus(), 0);
    },
    onChoose: (): void => setChoose((n) => n + 1),
  };
}

type KeeperFormProps = KeepersAppProps & {
  readonly token: string;
  readonly format: Format;
  readonly extras: KeeperExtras;
  readonly candidates: readonly Candidate[];
  /** Counts the fills from a league or a link; 0 while the list is typed by hand. */
  readonly fill: number;
  readonly onFilled: (next: readonly Candidate[]) => void;
  readonly filling: Parameters<typeof LeagueLoad>[0];
  readonly needsKey: Failure | null;
  readonly onKey: (key: string) => void;
  readonly onCandidates: (next: readonly Candidate[]) => void;
  readonly onExtras: (next: KeeperExtras) => void;
  readonly onKeyProblem: (failure: Failure | null) => void;
};

/** The form: the answer, the players and the rules. */
function KeeperForm(props: KeeperFormProps): JSX.Element {
  const { candidates, fill } = props;
  const answer = useComparison({ ...props, source: props.filling.setup.source });
  // Typed by hand, the button follows the list down the page from the second player on.
  const sticks = fill === 0 && candidates.length >= 2 && answer.result.state !== "ok";
  const list = (
    <Candidates
      key="list"
      {...props}
      onChange={props.onCandidates}
      values={answer.values}
      stuck={sticks ? <CompareButton answer={answer} /> : null}
    >
      <FillIn
        {...props.filling}
        espn={{
          fetch: props.fetch,
          serverUrl: props.serverUrl,
          token: props.token,
          onCandidates: props.onFilled,
        }}
        now={props.hash === "#fill" && keepersFromLink(props.search ?? "").length === 0}
      />
    </Candidates>
  );
  const side = (
    <div class="otk-side" key="side">
      {props.needsKey?.kind === "needs-key" && (
        <KeyForm wrongKey={props.needsKey.wrongKey} onKey={props.onKey} />
      )}
      <Compare {...props} answer={answer} button={!sticks} />
    </div>
  );
  return (
    <div class="otk-two">
      {/* With players to compare the answer stands first; on a laptop it is beside them. */}
      {candidates.length > 0 ? [side, list] : [list, side]}
      <div class="otk-more" key="more">
        <Others
          {...props}
          setup={props.filling.setup}
          maxKeepers={props.format.maxKeepers}
          earlier={props.filling.reader.earlier}
        />
        <KeeperRules format={props.format} extras={props.extras} onChange={props.onExtras} />
        <LeagueLoad {...props.filling} />
        <WhatItMeans />
      </div>
    </div>
  );
}

/** Instead of the form, for a league where every team starts from nothing, or keeps everyone. */
function NobodyKept(props: {
  readonly name: string;
  readonly dynasty: boolean;
  readonly onAnyway: () => void;
  readonly onChoose: () => void;
}): JSX.Element {
  return (
    <Empty
      heading={`${props.name} ${props.dynasty ? "is a dynasty league" : "starts fresh every year"}`}
      headingId="otk-nobody"
      below={
        <button type="button" class="ot-btn" onClick={props.onAnyway}>
          Work it out anyway
        </button>
      }
      link={{ label: "Choose another league", onClick: props.onChoose }}
    >
      {props.dynasty ? (
        <>
          Everyone stays on your team, so there are no keepers to choose. See what they are worth on{" "}
          <a href="/app/dynasty/">Dynasty values</a>.
        </>
      ) : (
        "There is nobody to keep, so nothing to work out here."
      )}
    </Empty>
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
            label="Order flips again in round"
            hint={'3 for "third-round reversal", blank if none'}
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

const SEE_TIERS = [{ label: "See the Board", href: "/app/board/" }] as const;

/** The "Compare" button, so the player view can press it. */
const COMPARE_ID = "otk-compare";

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

/** A player still to compare: the page has no numbers for him yet. */
function waiting(candidate: Candidate): TapPlayer {
  const run = (): void => document.getElementById(COMPARE_ID)?.click();
  return {
    ...candidate,
    facts: {
      tiles: [],
      ways: [{ label: "Compare my keepers", run }],
      note: "Compare your keepers to see his numbers here.",
    },
  };
}

/** Which players' boxes are open: those just added or missing a cost, and any whose
 * pencil was pressed. A fill folds the rest again. */
function useOpenLines(
  candidates: readonly Candidate[],
  draftType: Format["draftType"],
  fill: number,
) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const seen = useRef(fill);
  useLayoutEffect(() => {
    const again = seen.current !== fill;
    seen.current = fill;
    setOpen((was) => {
      const next = new Set(again ? [] : was);
      for (const c of candidates) {
        if (parseCost(c.cost, draftType) === null) next.add(c.playerId);
      }
      return next;
    });
  }, [candidates, fill, draftType]);
  const toggle = (id: string): void =>
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  return { open, toggle };
}

function Pencil(): JSX.Element {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
      <path
        d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"
        fill="none"
        stroke="currentColor"
        stroke-width="1.8"
        stroke-linejoin="round"
      />
    </svg>
  );
}

/** One player of the list: folded to what he costs and is worth, or with his boxes. */
function Line(props: {
  readonly candidate: Candidate;
  readonly draftType: Format["draftType"];
  /** What the comparison found of him, once there is one. */
  readonly option: KeeperOption | undefined;
  readonly open: boolean;
  readonly onToggle: () => void;
  readonly onCost: (cost: string) => void;
  readonly onRemove: () => void;
}): JSX.Element {
  const { candidate: c, option, open } = props;
  const snake = props.draftType !== "auction";
  const known = parseCost(c.cost, props.draftType) !== null;
  const box = useRef<HTMLInputElement>(null);
  const pressed = useRef(false);
  // A line its pencil opened can be folded by it again; one that opened by itself needs
  // no third control.
  const [pencilled, setPencilled] = useState(false);
  useEffect(() => {
    if (open && pressed.current) box.current?.focus();
    pressed.current = false;
  }, [open]);
  const shown = option === undefined ? waiting(c) : tapped(option);
  return (
    <li style={{ "--team": teamWash(c.team) }} data-open={open || undefined}>
      <PlayerCell
        source="sleeper"
        player={c}
        class="ot-taps"
        pic={<Tap player={shown} pic={<PlayerPic source="sleeper" player={c} />} />}
      />
      {open ? (
        <>
          <label>
            {snake ? "Costs round" : "Costs $"}
            <input
              ref={box}
              inputMode="numeric"
              maxLength={4}
              value={c.cost}
              aria-invalid={!known}
              onInput={(event) => props.onCost((event.target as HTMLInputElement).value)}
            />
          </label>
          <button
            type="button"
            class="otk-remove"
            title="Remove"
            aria-label={`Remove ${c.name}`}
            onClick={props.onRemove}
          >
            <span aria-hidden="true">×</span>
          </button>
        </>
      ) : (
        <span class="otk-line">
          {snake ? `Round ${c.cost}` : `$${c.cost}`}
          {option !== undefined && <small>value {option.value.toFixed(0)}</small>}
        </span>
      )}
      {known && (!open || pencilled) && (
        <button
          type="button"
          class="otk-remove"
          title="Edit"
          aria-label={`Edit ${c.name}`}
          aria-expanded={open}
          onClick={() => {
            pressed.current = true;
            setPencilled(true);
            props.onToggle();
          }}
        >
          <Pencil />
        </button>
      )}
    </li>
  );
}

function Candidates(
  props: KeepersAppProps & {
    readonly token: string;
    readonly format: Format;
    readonly candidates: readonly Candidate[];
    readonly fill: number;
    readonly values: ReadonlyMap<string, KeeperOption>;
    readonly onChange: (next: readonly Candidate[]) => void;
    readonly onKeyProblem: (failure: Failure | null) => void;
    /** What stands over the list: the way to fill it in one tap. */
    readonly children: JSX.Element;
    /** The Compare button, when it follows the list. */
    readonly stuck: JSX.Element | null;
  },
): JSX.Element {
  const { format, candidates, onChange } = props;
  const { open, toggle } = useOpenLines(candidates, format.draftType, props.fill);
  const setCost = (id: string, cost: string): void =>
    onChange(candidates.map((c) => (c.playerId === id ? { ...c, cost } : c)));
  return (
    <section class="ots-card" aria-labelledby="otk-players">
      <h2 id="otk-players" tabIndex={-1}>
        Players you may keep
      </h2>
      {props.children}
      {candidates.length > 0 && (
        <ul class="otk-list">
          {candidates.map((c) => (
            <Line
              key={c.playerId}
              candidate={c}
              draftType={format.draftType}
              option={props.values.get(c.playerId)}
              open={open.has(c.playerId)}
              onToggle={() => toggle(c.playerId)}
              onCost={(cost) => setCost(c.playerId, cost)}
              onRemove={() => onChange(candidates.filter((x) => x.playerId !== c.playerId))}
            />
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
      {props.stuck !== null && <div class="otk-stick">{props.stuck}</div>}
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
  | {
      readonly state: "ok";
      readonly plan: KeeperPlanOut;
      readonly snake: boolean;
      /** Saved for the league's practice setup. */
      readonly practice: boolean;
    }
  | { readonly state: "problem"; readonly message: string };

const NO_VALUES: ReadonlyMap<string, KeeperOption> = new Map();

/** The comparison of the list as it stands: asked by the button, and by itself once per
 * fill when every player has a cost. */
function useComparison(
  props: KeepersAppProps & {
    readonly token: string;
    readonly format: Format;
    readonly candidates: readonly Candidate[];
    readonly fill: number;
    /** The league "Your league" names. */
    readonly source: LeagueSetup["source"];
    readonly onKeyProblem: (failure: Failure | null) => void;
  },
) {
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
        const snake = format.draftType !== "auction";
        const practice = snake && keepForPractice(props.source, loaded.value, candidates);
        // The to-do list before the draft ticks "Choose your keepers" (#3197).
        const key = kindKeyOf(props.source);
        if (key !== null) rememberWorkedOut(props.storage, key, Date.now());
        setResult({ state: "ok", plan: loaded.value, snake, practice });
      } else if (loaded.kind === "needs-key") {
        props.onKeyProblem(loaded);
        setResult({ state: "idle" });
      } else {
        setResult({ state: "problem", message: loaded.message });
      }
    });
  };
  useLayoutEffect(() => {
    if (props.fill > 0) run();
  }, [props.fill]);
  const values =
    result.state === "ok" ? new Map(result.plan.options.map((o) => [o.playerId, o])) : NO_VALUES;
  // Asked before, and the list or the league is not what it was asked for.
  const changed = asked !== undefined && asked.question !== question;
  return { body, result, changed, run, values };
}

type Comparison = ReturnType<typeof useComparison>;

function CompareButton({ answer }: { readonly answer: Comparison }): JSX.Element {
  return (
    <button
      type="button"
      class="ot-btn"
      data-kind="primary"
      id={COMPARE_ID}
      disabled={answer.body === null}
      onClick={answer.run}
    >
      {answer.changed ? "Work it out again" : "Compare my keepers"}
    </button>
  );
}

function Compare(props: {
  readonly format: Format;
  readonly candidates: readonly Candidate[];
  readonly answer: Comparison;
  /** False while the button follows the list instead. */
  readonly button: boolean;
}): JSX.Element {
  const { format, candidates, answer } = props;
  const { body, result } = answer;
  return (
    <section class="ots-card" aria-labelledby="otk-result" aria-live="polite">
      <h2 id="otk-result">Which to keep</h2>
      {answer.changed && <p>Changed.</p>}
      {result.state === "working" && (
        <Skeleton shape="rows">
          <p class="ot-sr">Working it out…</p>
        </Skeleton>
      )}
      {(result.state === "idle" || result.state === "problem") && props.button && (
        <CompareButton answer={answer} />
      )}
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
      {result.state === "ok" && result.practice && (
        <a class="ot-btn" href="/app/practice/">
          Practice with these keepers
        </a>
      )}
    </section>
  );
}

/** Saves the advised keepers for the league's practice setup to fill in. True when there
 * are any to practice with. */
function keepForPractice(
  source: LeagueSetup["source"],
  plan: KeeperPlanOut,
  candidates: readonly Candidate[],
): boolean {
  if (source.kind !== "sleeper" && source.kind !== "espn") return false;
  const picks = candidates.flatMap((c) => {
    const { playerId: player, name, position } = c;
    const round = Number(c.cost);
    return plan.best.players.includes(player) ? [{ player, name, position, round }] : [];
  });
  saveMine(`${source.kind}:${source.id}`, picks);
  return picks.length > 0;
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
              {snake ? "Surplus, points" : "Surplus, $"}
            </th>
            <th scope="col" class="num">
              {snake ? "Chance still there" : "Likely price"}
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
            {o.round} {o.pickNo !== null && <small>(pick {o.pickNo})</small>}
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
  const base = `${plan.season} projections${plan.source !== null ? ` from ${sourceName(plan.source)}` : ""}${
    plan.research ? " with our research applied" : ""
  }${
    plan.standsInFor !== null
      ? ` (the ${plan.season} season stands in: ${
          plan.unread ? "newer projections couldn't be read" : "next season is not projected yet"
        })`
      : ""
  }.`;
  return snake
    ? `Surplus is in season points: what he adds to your lineup, less what that pick is worth. A pick's worth is the best player you could expect to still be there, from how far players really go from their average pick (fitted on 7,900 past Sleeper drafts), counted for what such a pick really adds to a finished team (measured by replaying real keeper drafts). Without a draft spot, the middle of the round is used. ${base}`
    : `Surplus is in dollars: what drafters would pay for him, less his keeper price. ${base}`;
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

export { DEFAULT_FORMAT };
