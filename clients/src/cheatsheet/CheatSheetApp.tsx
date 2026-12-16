/**
 * The backup cheat sheet: pick a Sleeper draft and your team, and get one printed page
 * (tiers per position, targets at each of your picks, an auction's prices) to draft
 * from if the screen or the connection fails. Read-only; the numbers come from what
 * the server already works out for the draft panel.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DraftSnapshot, ServedAdvice, AvailabilityReport } from "../core/api.gen";
import { draftIdFromInput } from "../core/sleeper";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Logo } from "../ui/Panel";
import {
  loadAdvice,
  loadBoard,
  loadOdds,
  type Failure,
  type Server,
  type SheetFetch,
} from "./load";
import {
  myPickNumbers,
  rowsOf,
  tiersByPosition,
  windowsOf,
  type PositionTiers,
  type Row,
  type Window,
} from "./sheet";

export interface CheatSheetProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: SheetFetch;
  readonly sleep?: (ms: number) => Promise<void>;
}

interface Made {
  readonly snapshot: DraftSnapshot;
  readonly slot: number;
  readonly served: ServedAdvice;
  readonly report: AvailabilityReport | null;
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
  return name === undefined || name === null || name === "" ? `Slot ${slot}` : `${slot}. ${name}`;
}

export function CheatSheetApp(props: CheatSheetProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [text, setText] = useState(() => loadRemembered(storage).draftId ?? "");
  const [step, setStep] = useState<Step>({ kind: "idle" });
  const server = (): Server => ({
    fetch: props.fetch,
    baseUrl: props.serverUrl,
    token,
    sleep: props.sleep ?? ((ms) => new Promise((done) => setTimeout(done, ms))),
  });
  const keep = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setStep({ kind: "idle" });
  };
  const findTeams = async (): Promise<void> => {
    const draftId = draftIdFromInput(text);
    if (draftId === null) {
      setStep({ kind: "problem", message: "That isn't a Sleeper draft link or number." });
      return;
    }
    setStep({ kind: "working", what: "Reading the draft" });
    const board = await loadBoard(server(), draftId);
    setStep(board.kind === "ok" ? { kind: "teams", draftId, snapshot: board.value } : board);
  };
  const make = async (draftId: string, snapshot: DraftSnapshot, slot: number): Promise<void> => {
    const remembered = loadRemembered(storage);
    saveRemembered(storage, {
      ...remembered,
      draftId,
      slots: { ...remembered.slots, [draftId]: slot },
    });
    setStep({ kind: "working", what: "Working out your sheet (this can take a few seconds)" });
    setStep(await build(server(), draftId, snapshot, slot));
  };
  return (
    <div class="ots-frame cs-frame">
      <header class="ots-header cs-noprint">
        <h1>
          <Logo size={26} /> OnTheClock <span>cheat sheet</span>
        </h1>
        <a href="../">Open the draft panel</a>
      </header>
      <StepView
        step={step}
        text={text}
        onText={setText}
        onFind={findTeams}
        onMake={make}
        onKey={keep}
        storage={storage}
      />
    </div>
  );
}

async function build(
  server: Server,
  draftId: string,
  snapshot: DraftSnapshot,
  slot: number,
): Promise<Step> {
  const [advice, odds] = await Promise.all([
    loadAdvice(server, draftId, slot),
    loadOdds(server, draftId, slot),
  ]);
  if (advice.kind !== "ok") return advice;
  if (odds !== null && "kind" in odds) return odds;
  return { kind: "sheet", made: { snapshot, slot, served: advice.value, report: odds } };
}

interface StepProps {
  readonly step: Step;
  readonly text: string;
  readonly onText: (text: string) => void;
  readonly onFind: () => Promise<void>;
  readonly onMake: (draftId: string, snapshot: DraftSnapshot, slot: number) => Promise<void>;
  readonly onKey: (key: string) => void;
  readonly storage: TextStore;
}

function StepView(props: StepProps): JSX.Element {
  const { step } = props;
  if (step.kind === "sheet") return <Sheet made={step.made} />;
  return (
    <section class="ots-card cs-noprint" aria-labelledby="cs-title">
      <h2 id="cs-title">Print a backup sheet</h2>
      <p>
        Pick your draft and your team. The sheet is one page: print it and keep it next to you in
        case the screen or the connection fails.
      </p>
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
      <Progress {...props} />
    </section>
  );
}

function Progress(props: StepProps): JSX.Element | null {
  const { step } = props;
  if (step.kind === "working") return <p role="status">{step.what}…</p>;
  if (step.kind === "problem") {
    return (
      <p class="otd-problem" role="alert">
        {step.message}
      </p>
    );
  }
  if (step.kind === "needs-key") return <KeyForm wrongKey={step.wrongKey} onKey={props.onKey} />;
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

function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otl-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (value.trim() !== "") props.onKey(value.trim());
      }}
    >
      <label>
        Access key
        <input
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(e) => setValue((e.target as HTMLInputElement).value)}
        />
      </label>
      <button type="submit">Save key</button>
      {props.wrongKey && <p role="alert">That key wasn't accepted.</p>}
    </form>
  );
}

// ------------------------------------------------------------------ the sheet

function money(n: number | null): string {
  return n === null ? "" : `$${n}`;
}

function PlayerName(props: { readonly row: Row; readonly auction: boolean }): JSX.Element {
  const { row } = props;
  return (
    <span class="cs-player">
      {row.name}
      {row.team !== null && <small> {row.team}</small>}
      {props.auction && row.price !== null && (
        <small class="cs-price">
          {" "}
          {money(row.price)}
          {row.bidUpTo !== null && row.bidUpTo > row.price ? `–${money(row.bidUpTo)}` : ""}
        </small>
      )}
    </span>
  );
}

function PositionCard(props: {
  readonly group: PositionTiers;
  readonly auction: boolean;
}): JSX.Element {
  return (
    <section class="cs-pos">
      <h3>{props.group.position}</h3>
      {props.group.tiers.map((tier) => (
        <p key={tier.number} class="cs-tier">
          <b>{tier.number}</b>
          {tier.rows.map((row) => (
            <PlayerName key={row.id} row={row} auction={props.auction} />
          ))}
        </p>
      ))}
    </section>
  );
}

function WindowRow(props: { readonly window: Window }): JSX.Element {
  const { window: w } = props;
  const names = (rows: readonly Row[]): string => rows.map((r) => r.name).join(", ");
  return (
    <tr>
      <th scope="row">
        {w.round}.{String(w.roundPick).padStart(2, "0")}
        <small> (#{w.pickNo})</small>
      </th>
      <td>{names(w.targets) || "—"}</td>
      <td>{names(w.ifFalls) || "—"}</td>
      <td class="cs-basis">{w.basis === "model" ? "model" : "ADP"}</td>
    </tr>
  );
}

export function Sheet(props: { readonly made: Made }): JSX.Element {
  const { snapshot, slot, served, report } = props.made;
  const context = snapshot.context;
  const rows = rowsOf(served);
  const auction = served.advice.auction;
  const groups = tiersByPosition(rows, context);
  const upcoming = myPickNumbers(context, slot).filter((p) => p.pickNo > snapshot.picksMade);
  const windows = windowsOf(upcoming, rows, report);
  return (
    <article class="cs-sheet" aria-label="Backup draft cheat sheet">
      <header class="cs-head">
        <h2>
          {context.season} draft — {teamLabel(snapshot, slot)}
        </h2>
        <p>
          {context.settings.teams} teams, {context.settings.rounds} rounds,{" "}
          {context.settings.draftType}
          {auction !== null && `, $${auction.budgetLeft} to spend, no bid above $${auction.maxBid}`}
        </p>
        <button type="button" class="cs-noprint" onClick={() => window.print()}>
          Print
        </button>
      </header>
      <div class="cs-grid">
        {groups.map((g) => (
          <PositionCard key={g.position} group={g} auction={auction !== null} />
        ))}
      </div>
      {windows.length > 0 && (
        <table class="cs-windows">
          <caption>Your picks: who should still be there</caption>
          <thead>
            <tr>
              <th scope="col">Pick</th>
              <th scope="col">Likely there, best first</th>
              <th scope="col">If he falls</th>
              <th scope="col">From</th>
            </tr>
          </thead>
          <tbody>
            {windows.map((w) => (
              <WindowRow key={w.pickNo} window={w} />
            ))}
          </tbody>
        </table>
      )}
      <p class="cs-foot">
        Tiers group players of one position whose value is close; take the last of a tier before
        reaching for the next position. Printed from OnTheClock
        {auction !== null &&
          "; prices are what the room is likely to pay up to the most worth bidding"}
        . “Model” picks come from the server's pick predictions, “ADP” picks are rougher guesses.
      </p>
    </article>
  );
}
