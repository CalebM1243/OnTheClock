/** What "Change" opens in the league row: the league's numbers, and the ways to fill them in
 * from a Sleeper, an ESPN or a Yahoo league. Loaded on its own (league-form-later.ts). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { YahooLeagueListed } from "../core/api.gen";
import { leagueIdFrom } from "../keepers/ask";
import { loadYahooLeagues } from "../league/load";
import { useAccountProbe } from "./account-probe";
import { loadKnownRead, loadLastSeason, type EspnKnown } from "./espn-known";
import {
  applyEspn,
  KEY_WORDS,
  readSleeperInto,
  readYahooInto,
  Said,
  savedUser,
  USERNAME,
  type LeagueBarProps,
  type PartProps,
} from "./LeagueBar";
import {
  benchOf,
  flexOf,
  lineupOf,
  MAX_TEAMS,
  fitTeams,
  MIN_TEAMS,
  sizeNote,
  scoringWords,
  withSlots,
  type LeagueSetup,
  type Lineup,
  type Scoring,
} from "./league-setup";
import type { Fix } from "./ready";
import { isSleeperId } from "./sleeper-id";

/** A number box that keeps what is typed: the value is taken over once what stands in the
 * box is a whole (or decimal) number in range, so typing "12" goes through "1" without
 * the page rounding it up on the way, and the box shows the saved value again on leaving. */
function NumberBox(props: {
  readonly label: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly step?: number;
  /** A box that may be left empty: empty is 0 ("not known"). */
  readonly blank?: boolean;
  /** The name the to-do list opens this box by. */
  readonly field?: Fix;
  readonly onValue: (value: number) => void;
}): JSX.Element {
  const shown = (value: number): string =>
    props.blank === true && value === 0 ? "" : String(value);
  const [text, setText] = useState(shown(props.value));
  // A league filled in (or any other change) shows in the box, unless it already says so.
  useEffect(() => {
    setText((typed) =>
      (typed.trim() === "" ? 0 : Number(typed)) === props.value ? typed : shown(props.value),
    );
  }, [props.value]);
  const decimal = props.step !== undefined && props.step < 1;
  return (
    <label data-field={props.field}>
      {props.label}
      <input
        type="number"
        inputMode={decimal ? "decimal" : "numeric"}
        min={props.min}
        max={props.max}
        step={props.step ?? 1}
        placeholder={props.blank === true ? "not known" : undefined}
        value={text}
        onInput={(e) => {
          const typed = e.currentTarget.value;
          setText(typed);
          if (props.blank === true && typed.trim() === "") {
            props.onValue(0);
            return;
          }
          const n = Number(typed);
          const fine = decimal || Number.isInteger(n);
          if (typed.trim() !== "" && Number.isFinite(n) && fine && n >= props.min && n <= props.max)
            props.onValue(n);
        }}
        onBlur={() => setText(shown(props.value))}
      />
    </label>
  );
}

type Setter = { readonly set: (p: Partial<LeagueSetup>) => void };

function Fields(props: LeagueBarProps & Setter) {
  const { leagueTeams: real = 0, teams } = props.setup;
  // A league the pages can't hold is told once what stands in for it (#1569).
  const note = real > 0 && fitTeams(real) === teams ? sizeNote(real) : "";
  return (
    <div class="ots-league-form">
      {note === "" ? null : <p class="ots-league-note">{note}</p>}
      <SizeFields {...props} />
      <DraftFields {...props} />
    </div>
  );
}

function SizeFields(props: LeagueBarProps & Setter) {
  const { setup, set } = props;
  const lineup = lineupOf(setup.slots);
  return (
    <>
      <NumberBox
        label="Teams"
        value={setup.teams}
        min={MIN_TEAMS}
        max={MAX_TEAMS}
        onValue={(teams) => set({ teams })}
      />
      <label data-field="scoring" data-check={!setup.scoringChecked}>
        Scoring
        <select
          value={setup.scoring}
          onChange={(e) => set({ scoring: e.currentTarget.value as Scoring, scoringChecked: true })}
        >
          <option value="ppr">PPR</option>
          <option value="half">Half PPR</option>
          <option value="std">Standard</option>
        </select>
      </label>
      <label>
        Quarterbacks
        <select
          value={lineup}
          onChange={(e) =>
            set({ slots: withSlots(setup.slots, { lineup: e.currentTarget.value as Lineup }) })
          }
        >
          <option value="1qb">1 QB</option>
          <option value="sf">Superflex</option>
          <option value="2qb">2 QB</option>
        </select>
      </label>
      <NumberBox
        label="Flex spots"
        value={flexOf(setup.slots)}
        min={0}
        max={3}
        onValue={(flex) => set({ slots: withSlots(setup.slots, { flex }) })}
      />
      <NumberBox
        label="Bench"
        value={benchOf(setup.slots)}
        min={0}
        max={30}
        onValue={(bench) => set({ slots: withSlots(setup.slots, { bench }) })}
      />
    </>
  );
}

function DraftFields(props: LeagueBarProps & Setter) {
  const { setup, set } = props;
  return (
    <>
      <NumberBox
        label="Your draft spot"
        field="slot"
        blank
        value={setup.slot}
        min={1}
        max={setup.teams}
        onValue={(slot) => set({ slot })}
      />
      <label>
        Draft type
        <select
          value={setup.auction ? "auction" : "snake"}
          onChange={(e) => set({ auction: e.currentTarget.value === "auction" })}
        >
          <option value="snake">Snake</option>
          <option value="auction">Auction</option>
        </select>
      </label>
      <label>
        Passing TD
        <select
          value={String(setup.passTd)}
          onChange={(e) => set({ passTd: e.currentTarget.value === "6" ? 6 : 4 })}
        >
          <option value="4">4 points</option>
          <option value="6">6 points</option>
        </select>
      </label>
      <NumberBox
        label="TE premium"
        value={setup.tePremium}
        min={0}
        max={2}
        step={0.25}
        onValue={(tePremium) => set({ tePremium })}
      />
    </>
  );
}

function SleeperFill(props: PartProps & { readonly onKeyNote: (on: boolean) => void }) {
  const { storage, set } = props;
  const [link, setLink] = useState(
    props.setup.source.kind === "sleeper" ? props.setup.source.id : "",
  );
  const [user, setUser] = useState(() => savedUser(storage));
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const { onKeyNote } = props;
  // The key note shows once on the bar: here while this form says it, else with the ESPN list.
  useEffect(() => onKeyNote(message === KEY_WORDS), [message]);
  const fill = async (): Promise<void> => {
    const id = leagueIdFrom(link);
    if (id === null) {
      setMessage("That isn't a Sleeper league link or number.");
      return;
    }
    if (!USERNAME.test(user.trim())) {
      setMessage("Type your Sleeper username.");
      return;
    }
    setBusy(true);
    setMessage("");
    setMessage(await readSleeperInto(props, set, id, user));
    setBusy(false);
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!busy) void fill();
      }}
    >
      <label>
        Sleeper league link
        <input value={link} onInput={(e) => setLink(e.currentTarget.value)} autoComplete="off" />
      </label>
      <label>
        Your Sleeper username
        <input
          value={isSleeperId(user) ? "" : user}
          onInput={(e) => setUser(e.currentTarget.value)}
          autoComplete="off"
        />
      </label>
      <button type="submit" class="ot-btn" aria-disabled={busy}>
        {busy ? "Reading…" : "Fill in from Sleeper"}
      </button>
      <Said message={message} />
    </form>
  );
}

function EspnFill(
  props: PartProps & {
    readonly quietKey: boolean;
  },
) {
  const [leagues, setLeagues] = useState<readonly EspnKnown[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => {
    let live = true;
    void loadKnownRead(props.fetch, props.serverUrl, props.token).then(async (got) => {
      const old =
        props.lastSeason === true && !got.needsKey
          ? await loadLastSeason(props.fetch, props.serverUrl, props.token)
          : [];
      if (!live) return;
      const newer = new Set(got.leagues.map((l) => l.leagueId));
      setLeagues([...got.leagues, ...old.filter((l) => !newer.has(l.leagueId))]);
      // A key put in since the refusal: its note (and the Google button) go.
      setNote(got.needsKey ? KEY_WORDS : (was) => (was === KEY_WORDS ? "" : was));
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  const usable = leagues.filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
  const said = props.quietKey && note === KEY_WORDS ? "" : note;
  if (usable.length === 0 && said === "") return null;
  return (
    <div class="ots-league-espn">
      {usable.map((league) => (
        <button
          type="button"
          class="ot-btn"
          key={league.leagueId}
          onClick={() => setNote(applyEspn(props.set, props.setup, props.storage, league))}
        >
          Use ESPN league {league.name ?? league.leagueId}
          {league.teams === null ? "" : ` (${league.teams} teams)`}
          {league.lastSeason === true ? ", as last season ended" : ""}
        </button>
      ))}
      <Said message={said} />
    </div>
  );
}

/** "Fill in from Yahoo", for each league of a connected Yahoo account. Asked only of a
 * server that has Yahoo on for this account, or for a league that is a Yahoo one already:
 * while Yahoo is switched off nothing is asked and nothing shows. */
function YahooFill(props: PartProps) {
  const [leagues, setLeagues] = useState<readonly YahooLeagueListed[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const wanted = useAccountProbe()?.yahoo === true || props.setup.source.kind === "yahoo";
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void loadYahooLeagues(props.fetch, props.serverUrl, props.token).then((got) => {
      if (live && got.kind === "ok") setLeagues(got.leagues);
    });
    return () => {
      live = false;
    };
  }, [wanted, props.fetch, props.serverUrl, props.token]);
  if (leagues.length === 0) return null;
  const fill = async (id: string): Promise<void> => {
    setBusy(true);
    setMessage("");
    setMessage(await readYahooInto(props, props.set, id));
    setBusy(false);
  };
  return (
    <div class="ots-league-espn">
      {leagues.map((league) => (
        <button
          type="button"
          class="ot-btn"
          key={league.leagueId}
          aria-disabled={busy}
          onClick={() => {
            if (!busy) void fill(league.leagueId);
          }}
        >
          {leagues.length === 1 ? "Fill in from Yahoo" : `Fill in from Yahoo: ${league.name}`}
        </button>
      ))}
      <Said message={message} />
    </div>
  );
}

export function LeagueForm(props: PartProps): JSX.Element {
  const { setup, set } = props;
  const [sleeperKeyNote, setSleeperKeyNote] = useState(false);
  return (
    <>
      {setup.scoringChecked ? null : (
        <div class="ots-league-fill">
          <p class="ots-league-note">
            ESPN's scoring isn't read from your league. Choose it below, or confirm it.
          </p>
          <button type="button" class="ot-btn" onClick={() => set({ scoringChecked: true })}>
            {scoringWords(setup.scoring)} is right
          </button>
        </div>
      )}
      <Fields {...props} />
      <div class="ots-league-fill" data-field="fill league">
        <strong class="ots-league-note">Fill in from a league</strong>
        <EspnFill {...props} quietKey={sleeperKeyNote} />
        {setup.source.kind === "yahoo" ? (
          <>
            <YahooFill {...props} />
            <details>
              <summary>Fill in from another site</summary>
              <SleeperFill {...props} onKeyNote={setSleeperKeyNote} />
            </details>
          </>
        ) : (
          <>
            <SleeperFill {...props} onKeyNote={setSleeperKeyNote} />
            <YahooFill {...props} />
          </>
        )}
      </div>
    </>
  );
}
