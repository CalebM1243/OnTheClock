/**
 * The cheat sheet: pick a Sleeper draft and your team, and get one printed page
 * (tiers per position, targets at each of your picks, an auction's prices) to draft
 * from if the screen or the connection fails. Read-only; the numbers come from what
 * the server already works out for the draft panel.
 */
import { Problem } from "../site/Problem";
import { Fragment, type JSX } from "preact";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { CallsLine } from "../calls/CallsLine";
import { bothPoints, countCalls } from "../calls/calls";
import type { DraftSnapshot, Sheet as SheetBody, SheetSettings } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { draftIdFromInput } from "../core/sleeper";
import { tagOf, type PlayerTag, type TagKind } from "../core/tags";
import { projectionNotes } from "../core/projection-notes";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { useTags } from "../dashboard/useTags";
import {
  loadBoard,
  loadKind,
  loadListNames,
  loadSheetFromSettings,
  loadSleeperSheet,
  type Failure,
  type Server,
  type SheetFetch,
} from "./load";
import {
  picksToCome,
  priceText,
  rowsOf,
  sameRows,
  isUnavailable,
  targetsMissing,
  targetsOut,
  tiersByPosition,
  turnsOf,
  windowsOf,
  type PositionTiers,
  type Row,
  type Window,
} from "./sheet";
import { SettingsForm } from "./SettingsForm";
import { MAX_STARTERS, startersIn } from "./settings";
import { keptHtml } from "./kept-sheet";
import {
  afterKeepers,
  keptLines,
  keptWord,
  markKept,
  owedKeepers,
  type SheetKeepers,
} from "./kept";
import { KeepersContext, useKeepers, type KeeperSource } from "./use-keepers";
import { MoneyPlan, planWords, useMoneyPlan, type PlanInput } from "./MoneyPlan";
import { KeepSheet } from "./KeepSheet";
import { SaveSheet } from "./SaveSheet";
import { MyListBlock, MyListSwitch, useMyList, type MyListState } from "./MyListBlock";
import { PlayerOpener } from "../player/Tap";
import { draftKey } from "../board/plan/model";
import { PlanBlock, SheetPlan } from "./PlanBlock";
import { MatesPage, MatesSwitch, SheetMates } from "./MatesPage";
import { SheetName } from "./SheetName";
import { PrintNote } from "../site/PrintNote";
import { sheetFileName, sheetFileText } from "./sheet-file";
import type { BoardPlayer } from "../core/api.gen";
import { roundPick } from "../core/round-pick";
import { drafted } from "../core/drafted";
import { NO_ROOKIES } from "../core/no-rookies";
import { useHeadingOnNew } from "../site/AgainButton";
import { PicksCredit } from "../site/PicksCredit";
import { PageHeader } from "../site/PageHeader";
import { ScheduleLink } from "../schedule/ScheduleLink";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { About } from "../site/About";
import { DraftsOnly } from "../site/DraftsOnly";
import { LeagueBar, type LeagueBarProps } from "../site/LeagueBar";
import { namedLeague } from "../site/named-league";
import { saveSetup, sheetSettings, type LeagueSetup, type RookieDraft } from "../site/league-setup";
import { loadSetupWithLeague } from "../site/league-link";
import { leagueKey, loadReady, printedFor, rememberPrinted, type Printed } from "../site/ready";
import { sendPrepDone } from "../site/prep-done";
import { kindKnown, rememberKind, sourceIsDynasty } from "../site/league-kind";
import { ThisSeasonOnly } from "../site/ThisSeasonOnly";
import { SiteFooter } from "../ui/SiteNav";

const NO_MARKS: ReadonlyMap<string, PlayerTag> = new Map();

export interface CheatSheetProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: SheetFetch;
  readonly sleep?: (ms: number) => Promise<void>;
  /** Reads the person's prep-board tags (marks on the sheet); without it, none. */
  readonly loadTags?: (token: string) => Promise<readonly PlayerTag[] | null>;
}

interface Made {
  readonly sheet: SheetBody;
  readonly slot: number;
  /** The league by name, when the sheet was made from its settings. */
  readonly league?: string;
  /** True when the draft spot was not known and the sheet shows pick 1: the title says so. */
  readonly spotNotKnown?: boolean;
  /** What this sheet is for, as of when it was made (the Get ready list keeps it at Print). */
  readonly for?: { readonly key: string; readonly printed: Printed };
  /** The sheet is for a rookie draft: rookies only, its rounds and the person's picks. */
  readonly rookie?: RookieDraft;
  /** The league's starting spots for defenders, which the sheet has no rounds for. */
  readonly defenders?: number;
  /** The settings it was made from, as one string. */
  readonly asked?: string;
  /** Whose money plan an auction's sheet from a draft link shows (PlanBlock.tsx). */
  readonly plan?: { readonly league: string; readonly kept: string };
  /** The person's own calls are left out of it (#3111). */
  readonly callsOff?: boolean;
}

type Step =
  | { readonly kind: "idle" }
  | { readonly kind: "working"; readonly what: string }
  | { readonly kind: "teams"; readonly draftId: string; readonly snapshot: DraftSnapshot }
  | { readonly kind: "sheet"; readonly made: Made }
  | Failure;

export function teamLabel(snapshot: DraftSnapshot, slot: number): string {
  const id = snapshot.context.slotToManagerId[String(slot)];
  const manager = snapshot.context.managers.find((m) => m.platformId === id);
  const name = manager?.teamName ?? manager?.displayName;
  return name === undefined || name === null || name === ""
    ? `Draft spot ${slot}`
    : `${slot}. ${name}`;
}

function serverOf(props: CheatSheetProps, token: string): Server {
  return {
    fetch: props.fetch,
    baseUrl: props.serverUrl,
    token,
    sleep: props.sleep ?? ((ms) => new Promise((done) => setTimeout(done, ms))),
  };
}

const NOT_A_LINK: Step = {
  kind: "problem",
  message: "That isn't a Sleeper draft link or number.",
};

/** Whether "Your league" is a dynasty one: as this device was told, else asked once. */
function useDynastyLeague(
  props: CheatSheetProps,
  token: string,
  source: LeagueSetup["source"],
): boolean {
  const { storage } = props;
  const id = source.kind === "sleeper" ? source.id : null;
  const [, setTold] = useState<string | null>(null);
  useEffect(() => {
    if (id === null || kindKnown(storage, id)) return undefined;
    let live = true;
    void loadKind(serverOf(props, token), id).then((kind) => {
      if (kind === null || !live) return;
      rememberKind(storage, id, kind);
      setTold(id);
    });
    return () => {
      live = false;
    };
  }, [id, token, storage]);
  return sourceIsDynasty(storage, source);
}

function Header(): JSX.Element {
  return (
    <>
      <PageHeader
        page="cheatsheet"
        heading="Cheat sheet"
        line="One page to print, in case the screen or the connection fails."
        class="cs-noprint"
      />
      <ScheduleLink class="cs-noprint" />
    </>
  );
}

const planOf = (step: Step): Made["plan"] => (step.kind === "sheet" ? step.made.plan : undefined);

/** The steps that read the server, and "Try again" for the last one asked. */
function useSteps(at: {
  readonly server: () => Server;
  readonly storage: CheatSheetProps["storage"];
  readonly text: string;
  readonly setup: LeagueSetup;
  readonly setStep: (step: Step) => void;
}) {
  const { server, storage, text, setup, setStep } = at;
  // The person's own calls count until they are left out, for this visit.
  const callsOff = useRef(false);
  const last = useRef<() => void>(() => undefined);
  const keepAsked = (ask: () => void): void => {
    last.current = ask;
  };
  const again = (): void => last.current();
  const findTeams = async (): Promise<void> => {
    keepAsked(() => void findTeams());
    const draftId = draftIdFromInput(text);
    if (draftId === null) return void setStep(NOT_A_LINK);
    setStep({ kind: "working", what: "Reading the draft" });
    const board = await loadBoard(server(), draftId);
    setStep(board.kind === "ok" ? { kind: "teams", draftId, snapshot: board.value } : board);
  };
  const make = async (draftId: string, snapshot: DraftSnapshot, slot: number): Promise<void> => {
    keepAsked(() => void make(draftId, snapshot, slot));
    const remembered = loadRemembered(storage);
    saveRemembered(storage, {
      ...remembered,
      draftId,
      slots: { ...remembered.slots, [draftId]: slot },
    });
    setStep({ kind: "working", what: "Working out your sheet (this can take a few seconds)" });
    const off = callsOff.current;
    const built = await build(server(), draftId, slot, setup.source, !off);
    setStep(built.kind === "sheet" ? { ...built, made: { ...built.made, callsOff: off } } : built);
  };
  const fromSettings = async (settings: SheetSettings, told = setup): Promise<void> => {
    keepAsked(() => void fromSettings(settings, told));
    setStep({ kind: "working", what: "Working out your sheet (this can take a few seconds)" });
    const off = callsOff.current;
    const answer = await loadSheetFromSettings(server(), settings, !off);
    if (answer.kind !== "ok") {
      setStep(answer);
      return;
    }
    const made = { ...madeFrom(answer.value, settings, told, storage), callsOff: off };
    setStep({ kind: "sheet", made });
  };
  const switchCalls = (off: boolean): void => {
    callsOff.current = off;
    again();
  };
  return { findTeams, make, fromSettings, again, switchCalls };
}

export function CheatSheetApp(props: CheatSheetProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [text, setText] = useState(() => loadRemembered(storage).draftId ?? "");
  const [step, setStep] = useState<Step>({ kind: "idle" });
  const [mode, setMode] = useState<Mode>("settings");
  // With no league saved by a prep page yet, the League page's league stands in, as on the
  // Board, Scouting and Practice: every prep page starts from the same league.
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  const tags = useTags(props.loadTags, token) ?? NO_MARKS;
  const dynasty = useDynastyLeague(props, token, setup.source);
  const changeSetup = (next: LeagueSetup): void => {
    // Kept as typed (a lineup with no starters says so and can't be sent); what is saved
    // is checked, so a lineup with no starters is saved as ESPN's usual one.
    saveSetup(storage, next);
    setSetup(next);
  };
  const server = (): Server => serverOf(props, token);
  const keep = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setStep({ kind: "idle" });
  };
  const { findTeams, make, fromSettings, again, switchCalls } = useSteps({
    server,
    storage,
    text,
    setup,
    setStep,
  });
  const byItself = useSheetByItself(setup, mode, step, (settings) => fromSettings(settings));
  const keepers = useKeepers(
    { serverUrl: props.serverUrl, token, fetch: props.fetch, storage },
    keeperSource(step, setup),
  );
  const View = byItself.shown ? ByItself : StepView;
  return (
    <div class="ots-frame cs-frame">
      <Header />
      <SheetPlan at={props} token={token} setup={setup} draft={planOf(step)}>
        <SheetMates
          server={{ fetch: props.fetch, serverUrl: props.serverUrl, token }}
          source={setup.source}
        >
          <KeepersContext.Provider value={keepers}>
            <View
              step={step}
              text={text}
              onText={setText}
              onFind={findTeams}
              onAgain={again}
              onMake={make}
              onCalls={switchCalls}
              onKey={keep}
              storage={storage}
              mode={mode}
              onMode={(next) => {
                byItself.stop();
                setMode(next);
                setStep({ kind: "idle" });
              }}
              onSettings={fromSettings}
              onSpot={spotChoice(setup, changeSetup, fromSettings)}
              setup={setup}
              onSetup={changeSetup}
              bar={{ serverUrl: props.serverUrl, token, fetch: props.fetch }}
              tags={tags}
              dynasty={dynasty}
              loadNames={(season) => loadListNames(server(), season)}
            />
          </KeepersContext.Provider>
        </SheetMates>
      </SheetPlan>
      <SiteFooter />
    </div>
  );
}

/** A league read from its site, with nothing the form would still have to ask: an
 * auction, a rookie draft, a typed league and a draft spot nobody knows have their own
 * questions first. */
function asksNothing(setup: LeagueSetup): boolean {
  const starters = startersIn(setup.slots);
  return (
    setup.source.kind !== "typed" &&
    setup.settingsRead &&
    setup.scoringChecked &&
    !setup.auction &&
    setup.slot !== 0 &&
    setup.rookie === undefined &&
    starters >= 1 &&
    starters <= MAX_STARTERS
  );
}

/** Keeps such a league's sheet made without a press: when the page opens, and again when
 * the league row reads something new. "Change settings" ends that and the form stays.
 * Nothing counts as printed. */
function useSheetByItself(
  setup: LeagueSetup,
  mode: Mode,
  step: Step,
  make: (settings: SheetSettings) => Promise<void>,
) {
  const [wanted, setWanted] = useState(true);
  const on = wanted && mode === "settings" && asksNothing(setup);
  const settings = on ? sheetSettings(setup) : null;
  const key = settings === null ? null : JSON.stringify(settings);
  const stale = step.kind === "idle" || (step.kind === "sheet" && step.made.asked !== key);
  useEffect(() => {
    if (settings !== null && stale) void make(settings);
  }, [key, stale]);
  // The page opens on its first sheet: nothing was pressed, so the focus stays.
  const opening = useRef(on);
  useHeadingOnNew(opening.current ? undefined : step.kind === "sheet");
  // A sheet is far longer than the form it takes the place of, and the browser keeps what
  // was below the form in view: the end of the sheet. It is read from its top.
  const made = step.kind === "sheet";
  useLayoutEffect(() => {
    if (made && !opening.current) window.scrollTo(0, 0);
  }, [made]);
  useEffect(() => {
    if (step.kind !== "idle" && step.kind !== "working") opening.current = false;
  }, [step.kind]);
  return {
    shown: on && (step.kind === "idle" || step.kind === "working" || step.kind === "sheet"),
    stop: () => setWanted(false),
  };
}

/** The sheet that made itself, under the league's row: the row reads the league again and
 * says what changed there, so it stays where it is while the sheet is worked out. */
function ByItself(props: StepProps): JSX.Element {
  return (
    <>
      <div class="cs-noprint">
        <LeagueBar
          setup={props.setup}
          onChange={props.onSetup}
          storage={props.storage}
          {...props.bar}
        />
        <DraftsOnly setup={props.setup} storage={props.storage} />
      </div>
      {props.step.kind === "sheet" ? (
        <StepView {...props} />
      ) : (
        <p role="status">Working out your sheet (this can take a few seconds)…</p>
      )}
    </>
  );
}

/** The spot chosen on the sheet itself: kept, and the sheet made again for it. */
function spotChoice(
  setup: LeagueSetup,
  keep: (next: LeagueSetup) => void,
  make: (settings: SheetSettings, told: LeagueSetup) => Promise<void>,
) {
  return (slot: number): void => {
    const next = { ...setup, slot };
    keep(next);
    void make(sheetSettings(next), next);
  };
}

/** A sheet made from the settings, with what it is for (the Get ready list keeps that when
 * it is printed): the settings sent and the league's date as they were at this moment. */
function madeFrom(
  sheet: SheetBody,
  settings: SheetSettings,
  setup: LeagueSetup,
  storage: TextStore,
): Made {
  const key = leagueKey(setup.source);
  const rookie = settings.pool === "rookies" ? setup.rookie : undefined;
  // A rookie sheet lists the picks the person holds, so it is not for a spot.
  const spotNotKnown = setup.slot === 0 && !setup.auction && rookie === undefined;
  const base = {
    ...(rookie === undefined ? {} : { rookie }),
    ...(rookie === undefined && setup.defenders > 0 ? { defenders: setup.defenders } : {}),
    sheet,
    slot: settings.slot,
    asked: JSON.stringify(settings),
    spotNotKnown,
    league: namedLeague(setup.source, storage),
  };
  if (key === null) return base;
  const facts = loadReady(storage).facts[key];
  const spot = spotNotKnown ? 0 : settings.slot;
  return { ...base, for: { key, printed: printedFor(settings, spot, facts, 0) } };
}

async function build(
  server: Server,
  draftId: string,
  slot: number,
  source: LeagueSetup["source"],
  own: boolean,
): Promise<Step> {
  const answer = await loadSleeperSheet(server, draftId, slot, own);
  if (answer.kind !== "ok") return answer;
  const sheet = answer.value;
  if (sheet.advice.advice.auction === null) return { kind: "sheet", made: { sheet, slot } };
  const plan = { league: draftKey(sheet.snapshot.context, source), kept: `draft:${draftId}` };
  return { kind: "sheet", made: { sheet, slot, plan } };
}

type Mode = "settings" | "sleeper";

interface StepProps {
  readonly step: Step;
  readonly text: string;
  readonly onText: (text: string) => void;
  readonly onAgain: () => void;
  readonly onFind: () => Promise<void>;
  readonly onMake: (draftId: string, snapshot: DraftSnapshot, slot: number) => Promise<void>;
  /** The person's own calls left out of the sheet, or counted again. */
  readonly onCalls: (off: boolean) => void;
  readonly onKey: (key: string) => void;
  readonly storage: TextStore;
  readonly mode: Mode;
  readonly onMode: (mode: Mode) => void;
  readonly onSettings: (settings: SheetSettings) => Promise<void>;
  readonly onSpot: (slot: number) => void;
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
  readonly bar: Pick<LeagueBarProps, "serverUrl" | "token" | "fetch">;
  readonly tags: ReadonlyMap<string, PlayerTag>;
  /** "Your league" is a dynasty one. */
  readonly dynasty: boolean;
  readonly loadNames: NonNullable<Parameters<typeof Sheet>[0]["loadNames"]>;
}

function ModeSwitch(props: { readonly mode: Mode; readonly onMode: (mode: Mode) => void }) {
  const button = (mode: Mode, text: string): JSX.Element => (
    <button type="button" aria-pressed={props.mode === mode} onClick={() => props.onMode(mode)}>
      {text}
    </button>
  );
  return (
    <div class="ot-seg cs-modes" role="group" aria-label="Make the sheet from">
      {button("settings", "League settings (ESPN or any league)")}
      {button("sleeper", "A Sleeper draft")}
    </div>
  );
}

function StepView(props: StepProps): JSX.Element {
  const { step } = props;
  if (step.kind === "sheet") {
    const { storage } = props;
    const made = step.made.for;
    // Printed for a league's settings (not for a Sleeper draft picked by link).
    const onPrint =
      props.mode === "settings" && made !== undefined
        ? () => {
            const printed = { ...made.printed, at: Date.now() };
            rememberPrinted(storage, made.key, printed);
            const { fetch, serverUrl, token } = props.bar;
            sendPrepDone(fetch, serverUrl, token, made.key, { printed });
          }
        : undefined;
    return (
      <Sheet
        made={step.made}
        tags={props.tags}
        storage={storage}
        loadNames={props.loadNames}
        onCalls={props.onCalls}
        dynasty={
          // A Sleeper draft says itself what league it is in.
          props.mode === "settings"
            ? props.dynasty
            : step.made.sheet.snapshot.context.leagueKind === "dynasty"
        }
        onBack={() => props.onMode(props.mode)}
        {...(props.mode === "settings" ? { onSpot: props.onSpot } : {})}
        {...(onPrint === undefined ? {} : { onPrint })}
      />
    );
  }
  return (
    <div class="cs-setup cs-noprint">
      <PaperPreview />
      <section class="ots-card" aria-label="Make the sheet">
        <SheetSource {...props} />
        <Progress {...props} />
        <About label="How this works">
          <p>
            The sheet has tiers per position, who should still be there at each of your picks, and
            in an auction what to pay.
          </p>
          {props.mode === "settings" && (
            <p>
              Players are in the order Sleeper drafters usually take them. ESPN's own list can
              differ.
            </p>
          )}
        </About>
      </section>
    </div>
  );
}

/** What the sheet is made from. It takes one tap: the settings are folded away, and with a
 * league chosen the choice of a Sleeper draft is too. */
function SheetSource(props: StepProps): JSX.Element {
  const { setup, mode } = props;
  const chosen = setup.source.kind !== "typed" && setup.settingsRead;
  // A Yahoo league's sheet is made from its settings: no Sleeper draft is offered.
  const modes =
    setup.source.kind === "yahoo" && mode === "settings" ? null : (
      <ModeSwitch mode={mode} onMode={props.onMode} />
    );
  const bar = (
    <LeagueBar setup={setup} onChange={props.onSetup} storage={props.storage} {...props.bar} />
  );
  if (mode === "settings") {
    return (
      <>
        {!chosen && modes}
        {bar}
        <DraftsOnly setup={setup} storage={props.storage} />
        <SettingsForm
          setup={setup}
          onSetup={props.onSetup}
          onMake={props.onSettings}
          typed={!chosen}
          unread={!chosen && setup.source.kind !== "typed"}
          {...(chosen && modes !== null ? { folded: modes } : {})}
        />
      </>
    );
  }
  return (
    <>
      {modes}
      <form
        class="otl-form"
        onSubmit={(event) => {
          event.preventDefault();
          void props.onFind();
        }}
      >
        <label>
          Sleeper draft link or ID
          <input
            value={props.text}
            maxLength={200}
            autocomplete="off"
            onInput={(e) => props.onText((e.target as HTMLInputElement).value)}
          />
        </label>
        <button type="submit">Find the teams</button>
      </form>
    </>
  );
}

const PREVIEW: readonly (readonly [string, readonly number[]])[] = [
  ["QB", [62, 48, 70]],
  ["RB", [80, 58, 72, 50]],
  ["WR", [70, 84, 52, 64]],
  ["TE", [56, 44, 66]],
  ["K", [50, 62]],
  ["DEF", [60, 46]],
];

/** What comes out of the printer, drawn small: the page's three columns and pick table. */
function PaperPreview(): JSX.Element {
  return (
    <div class="cs-paper" aria-hidden="true">
      <b />
      <div>
        {PREVIEW.map(([position, lines]) => (
          <span key={position} class="ot-hue" data-pos={position}>
            <strong>{position}</strong>
            {lines.map((width, i) => (
              <i key={i} style={{ width: `${width}%` }} />
            ))}
          </span>
        ))}
      </div>
      <em />
    </div>
  );
}

function Progress(props: StepProps): JSX.Element | null {
  const { step } = props;
  if (step.kind === "working") return <p role="status">{step.what}…</p>;
  if (step.kind === "problem") {
    return <Problem what="the cheat sheet" message={step.message} onRetry={props.onAgain} />;
  }
  if (step.kind === "needs-key") {
    return (
      <>
        <SignInRanOut />
        <KeyForm wrongKey={step.wrongKey} onKey={props.onKey} />
      </>
    );
  }
  if (step.kind === "teams") {
    return (
      <TeamPicker
        draftId={step.draftId}
        snapshot={step.snapshot}
        onMake={props.onMake}
        storage={props.storage}
      />
    );
  }
  return null;
}

function TeamPicker(props: {
  readonly draftId: string;
  readonly snapshot: DraftSnapshot;
  readonly onMake: StepProps["onMake"];
  readonly storage: TextStore;
}): JSX.Element {
  const { snapshot } = props;
  const teams = snapshot.context.settings.teams;
  const remembered = loadRemembered(props.storage).slots[props.draftId];
  const [slot, setSlot] = useState(remembered ?? 1);
  return (
    <form
      class="otl-form"
      onSubmit={(event) => {
        event.preventDefault();
        void props.onMake(props.draftId, snapshot, slot);
      }}
    >
      <label>
        Your team
        <select
          value={slot}
          onChange={(e) => setSlot(Number((e.target as HTMLSelectElement).value))}
        >
          {Array.from({ length: teams }, (_, i) => i + 1).map((n) => (
            <option key={n} value={n}>
              {teamLabel(snapshot, n)}
            </option>
          ))}
        </select>
      </label>
      <button type="submit">Make my sheet</button>
    </form>
  );
}

// ------------------------------------------------------------------ the sheet

/** Bare ids of the players the draft has already taken. */
function takenIds(snapshot: DraftSnapshot): ReadonlySet<string> {
  const ids = new Set<string>();
  for (const pick of snapshot.picks ?? []) {
    ids.add(bareId(pick.player.playerKey));
    ids.add(bareId(pick.player.platformId));
  }
  return ids;
}

const NO_TAGS: ReadonlyMap<string, PlayerTag> = new Map();

/** The marks that are printed: a star for a target, a cross for a player to avoid. They
 * read in black and white, and have a word for screen readers. */
const MARKS: Partial<Record<TagKind, { readonly glyph: string; readonly word: string }>> = {
  target: { glyph: "★", word: "on my list" },
  avoid: { glyph: "✕", word: "avoid" },
};

function markOf(tags: ReadonlyMap<string, PlayerTag>, row: Row): TagKind | undefined {
  const tag = tagOf(tags, row.id)?.tag;
  return tag === "target" || tag === "avoid" ? tag : undefined;
}

function Mark(props: { readonly kind: TagKind | undefined }): JSX.Element | null {
  const mark = props.kind === undefined ? undefined : MARKS[props.kind];
  if (mark === undefined) return null;
  return (
    <span class={`cs-mark cs-mark-${props.kind}`} role="img" aria-label={mark.word}>
      {mark.glyph}
    </span>
  );
}

/** Both numbers of a player the person made a call on (#3111). */
function CallNumbers({ row }: { readonly row: Row }): JSX.Element | null {
  if (row.call === undefined) return null;
  return (
    <small class="cs-call">
      {" "}
      <CallSign row={row} /> {bothPoints(row)}
    </small>
  );
}

function CallSign({ row }: { readonly row: Row }): JSX.Element | null {
  return row.call === undefined ? null : (
    <span role="img" aria-label="your own call">
      ◆
    </span>
  );
}

function PlayerName(props: {
  readonly row: Row;
  readonly auction: boolean;
  readonly tags: ReadonlyMap<string, PlayerTag>;
  /** Say his position, on a list that mixes them. */
  readonly position?: boolean;
}): JSX.Element {
  const { row } = props;
  return (
    <span class="cs-player" data-kept={row.kept}>
      <Mark kind={markOf(props.tags, row)} />
      <SheetName {...row} />
      {row.team !== null && <small> {row.team}</small>}
      {row.kept !== undefined && <small class="cs-kept"> {keptWord(row)}</small>}
      {props.position === true && <small> {row.position}</small>}
      {row.injury !== undefined && row.injury !== null && (
        <small class="cs-injury"> ({row.injury})</small>
      )}
      <CallNumbers row={row} />
      {props.auction && row.price !== null && (
        <small class="cs-price"> {priceText(row.price, row.bidUpTo)}</small>
      )}
    </span>
  );
}

function PositionCard(props: {
  readonly group: PositionTiers;
  readonly auction: boolean;
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element {
  return (
    <section class="cs-pos" id={`cs-${props.group.position}`}>
      <h3 class="ot-hue" data-pos={props.group.position}>
        {props.group.position}
      </h3>
      {props.group.tiers.map((tier) => (
        <p key={tier.number} class="cs-tier">
          <b>{tier.number}</b>
          {tier.rows.map((row) => (
            <PlayerName key={row.id} row={row} auction={props.auction} tags={props.tags} />
          ))}
        </p>
      ))}
      {props.group.out.length > 0 && (
        <p class="cs-tier cs-out">
          <b>Injured</b>
          {props.group.out.map((row) => (
            <PlayerName key={row.id} row={row} auction={props.auction} tags={props.tags} />
          ))}
        </p>
      )}
    </section>
  );
}

const COUNTS: Record<number, string> = { 2: "two", 3: "three" };

/** A dot after a pick's number: it rests on average draft position, not the forecast. */
function Rough(props: { readonly window: Window }): JSX.Element | null {
  return props.window.basis === "model" ? null : (
    <span class="cs-rough" role="img" aria-label="rougher guess">
      •
    </span>
  );
}

function Names(props: {
  readonly rows: readonly Row[];
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element {
  return (
    <>
      {props.rows.map((r, i) => (
        <Fragment key={r.id}>
          {i > 0 && ", "}
          <Mark kind={markOf(props.tags, r)} />
          <SheetName {...r} />
          {r.call !== undefined && " "}
          <CallSign row={r} />
        </Fragment>
      ))}
    </>
  );
}

const pickName = (w: Window): string => `${w.round}.${String(w.roundPick).padStart(2, "0")}`;

/** One turn's players: once when every pick lists the same ones, else a line a pick. */
function Cell(props: {
  readonly turn: readonly Window[];
  readonly list: "targets" | "ifFalls";
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element {
  const { turn, list, tags } = props;
  const lists = turn.map((w) => w[list]);
  if (sameRows(lists)) {
    return (
      <td>
        <Names rows={lists[0] ?? []} tags={tags} />
      </td>
    );
  }
  return (
    <td>
      {turn.map((w) => (
        <div key={w.pickNo}>
          <b>{pickName(w)}:</b> {w[list].length === 0 ? "–" : <Names rows={w[list]} tags={tags} />}
        </div>
      ))}
    </td>
  );
}

function TurnRow(props: {
  readonly turn: readonly Window[];
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element {
  const { turn, tags } = props;
  // "take two" needs one list with enough players on it.
  const shared = turn[0]?.targets ?? [];
  const take =
    turn.length > 1 && sameRows(turn.map((w) => w.targets)) && shared.length >= turn.length
      ? COUNTS[turn.length]
      : undefined;
  return (
    <tr>
      <th scope="row">
        {turn.map((w, i) => (
          <Fragment key={w.pickNo}>
            {i > 0 && " and "}
            <span class="cs-pick">
              {pickName(w)}
              <Rough window={w} />
            </span>
          </Fragment>
        ))}
        <small> ({turn.map((w) => `#${w.pickNo}`).join(", ")})</small>
        {take !== undefined && <small class="cs-take">take {take}</small>}
      </th>
      <Cell turn={turn} list="targets" tags={tags} />
      <Cell turn={turn} list="ifFalls" tags={tags} />
    </tr>
  );
}

function WindowsTable(props: {
  readonly windows: readonly Window[];
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element | null {
  const { windows, tags } = props;
  if (windows.length === 0) return null;
  return (
    <table class="cs-windows" id="cs-picks">
      <caption>Your picks: who to take at each one</caption>
      <thead>
        <tr>
          <th scope="col">Pick</th>
          <th scope="col">Take here: likely there now, gone by your next turn</th>
          <th scope="col">If he falls</th>
        </tr>
      </thead>
      <tbody>
        {turnsOf(windows).map((turn) => (
          <TurnRow key={turn[0]?.pickNo} turn={turn} tags={tags} />
        ))}
      </tbody>
    </table>
  );
}

/** What the dot means, under the table. Without any predictions the line below says it for
 * every pick (`predicted` false). */
function DotKey(props: {
  readonly windows: readonly Window[];
  readonly predicted: boolean;
}): JSX.Element | null {
  const dotted = props.windows.filter((w) => w.basis !== "model").length;
  if (dotted === 0 || !props.predicted) return null;
  return (
    <p class="cs-foot cs-dot-key">
      • {dotted === props.windows.length ? "These" : "Later"} picks go by where players usually get
      drafted, not by this league's own habits.
    </p>
  );
}

function noOddsText(made: Made): string {
  const why = made.sheet.noOddsBecause;
  return why === null || why === "" ? "" : ` (${why})`;
}

/** When the sheet's player numbers were read, in the reader's time zone, and the
 * reminder to print again. Never "Invalid Date": an unknown time says so. */
export function readAtLine(readAt: string | null | undefined, timeZone?: string): string {
  const when = readAt === null || readAt === undefined ? NaN : Date.parse(readAt);
  if (Number.isNaN(when)) {
    return "It isn't known when these player numbers were read. Print again on draft day.";
  }
  const text = new Date(when).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    ...(timeZone === undefined ? {} : { timeZone }),
  });
  return `Player numbers read ${text}. Print again on draft day.`;
}

/** "Sunday Crew, pick 3": the league (or the drafter, or the season) and the draft spot. */
export function sheetTitle(made: Made): string {
  const { snapshot, advice: served } = made.sheet;
  const context = snapshot.context;
  const id = context.slotToManagerId[String(made.slot)];
  const manager = context.managers.find((m) => m.platformId === id);
  const name =
    made.league ?? manager?.teamName ?? manager?.displayName ?? `${context.season} draft`;
  if (served.advice.auction !== null) return name;
  const noSpot = made.spotNotKnown === true || made.rookie !== undefined;
  return noSpot ? name : `${name}, pick ${made.slot}`;
}

/** An auction's money. What is kept for defenders was taken off before the server priced
 * the sheet, so it is added back to say what there is to spend. */
function moneyWords(
  auction: { readonly budgetLeft: number; readonly maxBid: number },
  defenders: number,
): string {
  const kept = defenders > 0 ? `, $${defenders} of it kept for your defenders` : "";
  return `, $${auction.budgetLeft + defenders} to spend${kept}, no bid above $${auction.maxBid}`;
}

/** The draft in one line, and what the sheet leaves to the reader: both printed. */
function SheetFacts({ made }: { readonly made: Made }): JSX.Element {
  const { snapshot, advice: served } = made.sheet;
  const { teams, rounds, draftType } = snapshot.context.settings;
  const auction = served.advice.auction;
  const { rookie, defenders = 0 } = made;
  const all = (rookie?.rounds ?? rounds) + defenders;
  return (
    <>
      <p>
        {teams} teams, {all} rounds
        {defenders > 0 && `: ${rounds} here, ${defenders} for your defenders`},{" "}
        {rookie === undefined ? draftType : "rookies only"}
        {auction !== null && moneyWords(auction, defenders)}
      </p>
      {defenders > 0 && (
        <p>
          Pick your {defenders === 1 ? "defender" : `${defenders} defenders`} yourself.{" "}
          {auction === null
            ? "Others start taking them in the middle rounds, so players last longer than this sheet says."
            : `This sheet keeps $${defenders} for them${defenders === 1 ? "" : ", $1 each"}.`}
        </p>
      )}
    </>
  );
}

function SheetHead(props: {
  readonly made: Made;
  readonly dynasty: boolean;
  readonly onBack?: (() => void) | undefined;
  readonly onPrint?: (() => void) | undefined;
  readonly onSpot?: ((slot: number) => void) | undefined;
  readonly mine: MyListState;
  readonly keep: (at: Date) => string;
  readonly file: () => string;
}): JSX.Element {
  const { snapshot, advice: served } = props.made.sheet;
  const context = snapshot.context;
  return (
    <header class="cs-head">
      <h2>{sheetTitle(props.made)}</h2>
      {props.made.spotNotKnown === true && (
        <SpotLine slot={props.made.slot} teams={context.settings.teams} onSpot={props.onSpot} />
      )}
      <div class="cs-facts">
        <SheetFacts made={props.made} />
        <YourPicks rookie={props.made.rookie} teams={context.settings.teams} />
        {props.dynasty && (
          <ThisSeasonOnly
            class="cs-readat"
            linkClass="cs-noprint"
            season={served.projections.season}
          />
        )}
        <p class="cs-readat">{readAtLine(served.projections.readAt)}</p>
      </div>
      <div class="cs-actions">
        <button
          type="button"
          class="cs-noprint"
          onClick={() => {
            props.onPrint?.();
            window.print();
          }}
        >
          Print or save as PDF
        </button>
        <PrintNote class="cs-noprint cs-printnote" />
        <SaveSheet text={props.file} />
        {props.onBack !== undefined && (
          <button type="button" class="cs-noprint cs-back" onClick={props.onBack}>
            Change settings
          </button>
        )}
        <MyListSwitch mine={props.mine} />
        <MatesSwitch league={context.leagueId} />
        <a class="ot-btn cs-noprint" data-wrap="true" href="/app/this-or-that/">
          Build your list: this or that
        </a>
        <KeepSheet page={props.keep} />
      </div>
    </header>
  );
}

/** The picks the person holds in a rookie draft, traded ones counted. */
function YourPicks(props: {
  readonly rookie: RookieDraft | undefined;
  readonly teams: number;
}): JSX.Element | null {
  const picks = props.rookie?.picks ?? [];
  if (picks.length === 0) return null;
  return <p>Your picks: {picks.map((n) => roundPick(n, props.teams)).join(", ")}</p>;
}

/** Every rookie on one list, best first, beside the lists by position: a rookie draft is
 * short enough to read straight down. */
function ByPlace(props: {
  readonly rows: readonly Row[];
  readonly auction: boolean;
  readonly tags: ReadonlyMap<string, PlayerTag>;
}): JSX.Element {
  return (
    <section class="cs-pos cs-place">
      <h3>By place</h3>
      {props.rows.map((row, i) => (
        <p key={row.id} class="cs-tier">
          <b>{i + 1}</b>
          <PlayerName row={row} auction={props.auction} tags={props.tags} position />
        </p>
      ))}
    </section>
  );
}

/** The rows of the list by place: a whole rookie draft and a round over. */
function placedRows(made: Made, rows: readonly Row[]): readonly Row[] {
  if (made.rookie === undefined) return [];
  const { settings, roster } = made.sheet.snapshot.context;
  return rows
    .filter((r) => !isUnavailable(r) && drafted(roster.slots, r.position))
    .sort((a, b) => b.value - a.value)
    .slice(0, settings.teams * (made.rookie.rounds + 1));
}

const ORDINALS: Record<number, string> = { 1: "st", 2: "nd", 3: "rd" };

/** The spot isn't known: which pick is shown, and the list to say it. */
function SpotLine(props: {
  readonly slot: number;
  readonly teams: number;
  readonly onSpot?: ((slot: number) => void) | undefined;
}): JSX.Element {
  return (
    <div class="cs-spot-line">
      <span role="note">
        Shown for the {props.slot}
        {ORDINALS[props.slot] ?? "th"} pick.
      </span>
      {props.onSpot !== undefined && (
        <label class="cs-noprint">
          Choose your spot
          <select value="0" onChange={(e) => props.onSpot?.(Number(e.currentTarget.value))}>
            <option value="0">Not set yet</option>
            {Array.from({ length: props.teams }, (_, i) => (
              <option key={i + 1} value={String(i + 1)}>
                Spot {i + 1}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}

/** On a phone: the positions, kept at the top to jump between. Not printed. */
function Jumps(props: {
  readonly groups: readonly PositionTiers[];
  readonly picks: boolean;
  readonly money: boolean;
}): JSX.Element {
  return (
    <nav class="cs-jump cs-noprint" aria-label="Jump to">
      {props.groups.map((g) => (
        <a key={g.position} href={`#cs-${g.position}`}>
          {g.position}
        </a>
      ))}
      {props.picks && <a href="#cs-picks">Picks</a>}
      {props.money && <a href="#cs-money">Money</a>}
    </nav>
  );
}

/** The sheet's marks: the key (only for marks that appear) and the targets who are out. */
function MarksNote(props: {
  /** The players whose names are printed on the sheet (not all the server sent). */
  readonly printed: readonly Row[];
  /** Targets listed out, named in their own line; none while another season stands in. */
  readonly out: readonly Row[];
  readonly tags: ReadonlyMap<string, PlayerTag>;
  readonly taken: ReadonlySet<string>;
}): JSX.Element | null {
  const { out } = props;
  const missing = targetsMissing([...props.printed, ...out], props.tags, props.taken);
  const marks = new Set(props.printed.map((r) => markOf(props.tags, r)));
  const key = [
    marks.has("target") && "★ on your list",
    marks.has("avoid") && "✕ player to avoid",
    props.printed.some((r) => r.call !== undefined) && "◆ your own call, not a projection of ours",
  ]
    .filter((x) => x !== false)
    .join(" · ");
  if (key === "" && out.length === 0 && missing === 0) return null;
  return (
    <div class="cs-marks">
      {key !== "" && <p class="cs-key">Key: {key}</p>}
      {out.length > 0 && (
        <p class="cs-hurt">
          Out on your list:{" "}
          {out.map((r, i) => (
            <Fragment key={r.id}>
              {i > 0 && ", "}
              <SheetName {...r} /> ({(r.injury ?? "").trim()})
            </Fragment>
          ))}
        </p>
      )}
      {missing > 0 && (
        <p class="cs-hurt">
          {missing === 1
            ? "1 player on your list isn't on this sheet."
            : `${missing} players on your list aren't on this sheet.`}{" "}
          Look at My list on the Board.
        </p>
      )}
    </div>
  );
}

/** What is on the sheet, worked out from what the server sent: the screen, the paper and
 * the page kept on the phone all show this. */
function sheetParts(
  made: Made,
  tags: ReadonlyMap<string, PlayerTag>,
  keepers: SheetKeepers | null,
) {
  const { snapshot, advice: served, availability: report, board } = made.sheet;
  const context = snapshot.context;
  // A rookie draft holds no kept player.
  const kept = made.rookie === undefined ? keepers : null;
  const rows = markKept(rowsOf(served, board), kept);
  const rookie = made.rookie;
  const standsIn = served.projections.standsInFor !== null;
  const groups = tiersByPosition(rows, context, standsIn).filter(
    (g) => rookie === undefined || g.tiers.length + g.out.length > 0,
  );
  // Who should still be there is worked out from full drafts: not for a rookie draft.
  const { left, spent } = afterKeepers(
    picksToCome(snapshot, made.slot),
    // An auction's keeper costs money, not a round.
    served.advice.auction === null ? kept : null,
    takenIds(snapshot),
  );
  const open = rows.filter((r) => r.kept === undefined);
  const windows = rookie === undefined ? windowsOf(left, open, report, context.settings.teams) : [];
  const owed = served.advice.auction === null ? [] : owedKeepers(kept, rows, takenIds(snapshot));
  const keptSaid = kept === null ? [] : keptLines(kept, rows, spent, owed);
  const placed = placedRows(made, rows);
  // Only what is printed counts for the marks, the key and "isn't on this sheet".
  const printed = [
    ...groups.flatMap((g) => [...g.tiers.flatMap((t) => t.rows), ...g.out]),
    ...windows.flatMap((w) => [...w.targets, ...w.ifFalls]),
    ...placed,
  ];
  // Injury statuses of a season that is over are not shown as out (as in the tiers).
  const out = standsIn ? [] : targetsOut(rows, tags);
  return { rows, groups, windows, placed, printed, out, keptSaid };
}

/** What an auction's money plan is made from; null for any other draft. The players already
 * the person's (keepers, and any bought) keep their price and their spot. */
function planInput(
  made: Made,
  rows: readonly Row[],
  keepers: SheetKeepers | null,
): PlanInput | null {
  const { snapshot, advice: served } = made.sheet;
  const auction = served.advice.auction;
  if (auction === null || made.rookie !== undefined) return null;
  const mine = snapshot.context.slotToManagerId[String(made.slot)];
  const bought = (snapshot.picks ?? [])
    .filter((pick) => mine !== undefined && pick.manager.platformId === mine)
    .map((pick) => ({
      id: pick.player.platformId,
      team: pick.player.nflTeam,
      name: pick.player.name,
      position: pick.player.position,
      paid: pick.auctionAmount ?? 0,
    }));
  const owed = owedKeepers(keepers, rows, takenIds(snapshot));
  return {
    context: snapshot.context,
    rows: rows.filter((r) => r.kept === undefined),
    money: Math.max(0, auction.budgetLeft - owed.reduce((sum, k) => sum + k.paid, 0)),
    bought: [...bought, ...owed],
    defenders: made.defenders ?? 0,
  };
}

const callNote = (printed: readonly Row[]): string[] =>
  printed.some((r) => r.call !== undefined)
    ? ["◆ is your own call on a player, not a projection of ours."]
    : [];

/** The sheet on the screen as the page to keep on the phone. */
function keptPage(
  made: Made,
  parts: ReturnType<typeof sheetParts>,
  tags: ReadonlyMap<string, PlayerTag>,
  dynasty: boolean,
  at: Date,
  file: string,
  money: readonly string[],
  list: MyListState,
): string {
  const { snapshot, advice: served, availability: report } = made.sheet;
  const { teams, rounds, draftType } = snapshot.context.settings;
  const auction = served.advice.auction;
  const { rookie, defenders = 0 } = made;
  const spend = auction === null ? "" : moneyWords(auction, defenders);
  const mine = (rookie?.picks ?? []).map((n) => roundPick(n, teams));
  const facts = [
    `${teams} teams, ${(rookie?.rounds ?? rounds) + defenders} rounds, ${
      rookie === undefined ? draftType : "rookies only"
    }${spend}`,
    ...(made.spotNotKnown === true ? [`Shown for draft spot ${made.slot}.`] : []),
    ...parts.keptSaid,
    ...(mine.length > 0 ? [`Your picks: ${mine.join(", ")}`] : []),
    ...(dynasty ? [`A dynasty league: these tiers rate one season only.`] : []),
    readAtLine(served.projections.readAt),
  ];
  const hurt = parts.out.map((r) => `${r.name} (${(r.injury ?? "").trim()})`);
  return keptHtml({
    title: sheetTitle(made),
    facts,
    made: at.toLocaleString("en-US", {
      weekday: "long",
      month: "long",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }),
    auction: auction !== null,
    file: { name: sheetFileName(at), text: file },
    groups: parts.groups,
    windows: parts.windows,
    placed: parts.placed,
    money,
    ...(list.on ? { mine: list.list } : {}),
    notes: [
      ...callNote(parts.printed),
      ...(hurt.length > 0 ? [`Out on your list: ${hurt.join(", ")}`] : []),
      ...(parts.windows.length > 0 && report === null
        ? [`No pick predictions${noOddsText(made)}, so every pick here is a rougher guess.`]
        : []),
      ...projectionNotes(served),
    ],
    markOf: (row) => {
      const mark = markOf(tags, row);
      return mark === "target" || mark === "avoid" ? mark : undefined;
    },
  });
}

/** The sheet as a spreadsheet: its rows, then listed players it doesn't hold. */
function fileText(
  made: Made,
  rows: readonly Row[],
  tags: ReadonlyMap<string, PlayerTag>,
  mine: MyListState,
): string {
  const { snapshot, advice: served } = made.sheet;
  return sheetFileText({
    rows: [...rows, ...mine.others],
    context: snapshot.context,
    standsIn: served.projections.standsInFor !== null,
    auction: served.advice.auction !== null,
    tags,
    listOrder: mine.list.entries.map((entry) => entry.id),
  });
}

/** What the sheet can't say, and where its numbers are from. */
function Foot(props: { readonly made: Made; readonly picks: boolean }): JSX.Element {
  const { made, picks } = props;
  const { advice: served, availability: report } = made.sheet;
  return (
    <>
      {picks && report === null && (
        <p class="cs-foot">
          No pick predictions{noOddsText(made)}, so every pick here is a rougher guess.
        </p>
      )}
      {!picks && served.advice.auction === null && made.rookie === undefined && (
        <p class="cs-foot">
          We can't say who lasts: there are no predictions or average picks for this draft
          {noOddsText(made)}.
        </p>
      )}
      {projectionNotes(served).map((note) => (
        <p key={note} class="cs-foot">
          {note}
        </p>
      ))}
    </>
  );
}

function KeptSaid(props: { readonly lines: readonly string[] }): JSX.Element | null {
  if (props.lines.length === 0) return null;
  return (
    <div class="cs-marks">
      <p class="cs-kept-said">{props.lines.join(" ")}</p>
    </div>
  );
}

/** The league whose keepers the sheet marks: the one it was made for, or a draft link's. */
function keeperSource(step: Step, setup: LeagueSetup): KeeperSource | null {
  if (step.kind !== "sheet") return null;
  const { made } = step;
  if (made.asked === undefined) {
    const id = made.sheet.snapshot.context.leagueId;
    return typeof id === "string" && id !== "" ? { site: "sleeper", id } : null;
  }
  const { source } = setup;
  return source.kind === "sleeper" || source.kind === "espn"
    ? { site: source.kind, id: source.id }
    : null;
}

export function Sheet(props: {
  readonly made: Made;
  readonly tags?: ReadonlyMap<string, PlayerTag>;
  /** A dynasty league's sheet says that its tiers rate one season. */
  readonly dynasty?: boolean;
  readonly onBack?: () => void;
  /** The draft spot chosen on a sheet made without one. */
  readonly onSpot?: (slot: number) => void;
  /** Told when Print is pressed (the Get ready list keeps what the sheet was printed for). */
  readonly onPrint?: () => void;
  /** Where an auction's money plan is kept; without it, only while the page is open. */
  readonly storage?: TextStore;
  /** The person's own calls left out, or counted again; without it, no such choice. */
  readonly onCalls?: (off: boolean) => void;
  /** Reads the board, for listed players the sheet doesn't hold. */
  readonly loadNames?: (season: string) => Promise<readonly BoardPlayer[] | null>;
}): JSX.Element {
  const tags = props.tags ?? NO_TAGS;
  const { snapshot, advice: served, availability: report } = props.made.sheet;
  const auction = served.advice.auction;
  const rookie = props.made.rookie;
  const keepers = useContext(KeepersContext);
  const parts = sheetParts(props.made, tags, keepers);
  const plan = useMoneyPlan(planInput(props.made, parts.rows, keepers));
  const { rows, groups, windows, placed, printed, out } = parts;
  const mine = useMyList(tags, rows, snapshot.context.season, props.loadNames, props.storage);
  const file = (): string => fileText(props.made, rows, tags, mine);
  const keep = (at: Date): string => {
    const money = plan === null ? [] : planWords(plan);
    return keptPage(props.made, parts, tags, props.dynasty === true, at, file(), money, mine);
  };
  return (
    <PlayerOpener platform="sleeper">
      <article class="cs-sheet" aria-label="Draft cheat sheet">
        <SheetHead
          made={props.made}
          dynasty={props.dynasty === true}
          onBack={props.onBack}
          onPrint={props.onPrint}
          onSpot={props.onSpot}
          mine={mine}
          keep={keep}
          file={file}
        />
        <Jumps groups={groups} picks={windows.length > 0} money={plan !== null} />
        {props.onCalls !== undefined && (
          <CallsLine
            count={countCalls(rows)}
            off={props.made.callsOff === true}
            onSwitch={props.onCalls}
            class="cs-calls"
            button="cs-noprint"
          />
        )}
        <MarksNote printed={printed} out={out} tags={tags} taken={takenIds(snapshot)} />
        <KeptSaid lines={parts.keptSaid} />
        <PlanBlock players={rows} at={snapshot.context} loadNames={props.loadNames} />
        <MyListBlock mine={mine} auction={auction !== null} />
        {rookie !== undefined && rows.length === 0 && <p class="cs-foot">{NO_ROOKIES}</p>}
        <div class="cs-grid">
          {placed.length > 0 && <ByPlace rows={placed} auction={auction !== null} tags={tags} />}
          {groups.map((g) => (
            <PositionCard key={g.position} group={g} auction={auction !== null} tags={tags} />
          ))}
        </div>
        {plan !== null && <MoneyPlan plan={plan} readAt={served.projections.readAt} />}
        <WindowsTable windows={windows} tags={tags} />
        <DotKey windows={windows} predicted={report !== null} />
        <Foot made={props.made} picks={windows.length > 0} />
        <PicksCredit from={props.made.sheet.picksFrom} class="cs-foot" />
        <p class="cs-foot">
          Players in a tier are about equal: take the last one of a tier before you move to another
          position. Printed from Handcuff
          {auction !== null &&
            "; prices run from what others will likely pay to the most worth bidding"}
          .
        </p>
        <MatesPage league={snapshot.context.leagueId} />
      </article>
    </PlayerOpener>
  );
}
