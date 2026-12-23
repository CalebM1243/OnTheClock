/**
 * "Your league": the one place the draft prep pages ask about your league. A line of plain
 * words and Change, which opens the form in the page; the fields are named the same on
 * every page. A league can be filled in from Sleeper (its link and your username) or from
 * an ESPN league the extension read; ESPN's scoring isn't read, so it stays "check this"
 * until the person has looked at it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EspnLeagueKept } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFormat } from "../core/api.gen";
import { leagueIdFrom, readLeague, type KeepersFetch } from "../keepers/load";
import { cleanSlots } from "../cheatsheet/settings";
import { loadEspnLeagues, type LeagueFetch } from "../league/load";
import {
  MAX_TEAMS,
  fitTeams,
  sizeNote,
  MIN_TEAMS,
  benchOf,
  cleanSetup,
  describeSetup,
  scoringWords,
  flexOf,
  lineupOf,
  saveSetup,
  withSlots,
  type LeagueSetup,
  type Lineup,
  type Scoring,
} from "./league-setup";

const USER_KEY = "ontheclock.keepers.sleeperUser.v1";

export type BarFetch = (
  url: string,
  init: {
    headers: Record<string, string>;
    signal?: AbortSignal;
    credentials?: "same-origin";
    method?: "GET";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export interface LeagueBarProps {
  readonly setup: LeagueSetup;
  readonly onChange: (setup: LeagueSetup) => void;
  readonly storage: TextStore;
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BarFetch;
  /** One line about a setting this page can't use ("This page has no 2-QB list."). */
  readonly note?: string;
}

function useSetup(props: LeagueBarProps): (patch: Partial<LeagueSetup>) => void {
  return (patch) => {
    const merged = cleanSetup({ ...props.setup, ...patch }, props.setup);
    saveSetup(props.storage, merged);
    props.onChange(merged);
  };
}

/** A number box that keeps what is typed: the value is taken over once what stands in the
 * box is a whole (or decimal) number in range, so typing "12" goes through "1" without
 * the page rounding it up on the way, and the box shows the saved value again on leaving. */
function NumberBox(props: {
  readonly label: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly step?: number;
  readonly onValue: (value: number) => void;
}): JSX.Element {
  const [text, setText] = useState(String(props.value));
  // A league filled in (or any other change) shows in the box, unless it already says so.
  useEffect(() => {
    setText((typed) => (Number(typed) === props.value ? typed : String(props.value)));
  }, [props.value]);
  const decimal = props.step !== undefined && props.step < 1;
  return (
    <label>
      {props.label}
      <input
        type="number"
        inputMode={decimal ? "decimal" : "numeric"}
        min={props.min}
        max={props.max}
        step={props.step ?? 1}
        value={text}
        onInput={(e) => {
          const typed = e.currentTarget.value;
          setText(typed);
          const n = Number(typed);
          const fine = decimal || Number.isInteger(n);
          if (typed.trim() !== "" && Number.isFinite(n) && fine && n >= props.min && n <= props.max)
            props.onValue(n);
        }}
        onBlur={() => setText(String(props.value))}
      />
    </label>
  );
}

type Setter = { readonly set: (p: Partial<LeagueSetup>) => void };

function Fields(props: LeagueBarProps & Setter) {
  return (
    <div class="ots-league-form">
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
      <label>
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

function failureWords(
  failure: { kind: "needs-key"; wrongKey: boolean } | { kind: "problem"; message: string },
): string {
  return failure.kind === "needs-key"
    ? "This server wants an access key: put it in on the Account page."
    : failure.message;
}

/** A league filled in from Sleeper: its link and your username. */
function savedUser(storage: LeagueBarProps["storage"]): string {
  try {
    return storage.getItem(USER_KEY) ?? "";
  } catch {
    return ""; // storage that is blocked: the box starts empty
  }
}

function sleeperSetup(l: LeagueFormat, id: string, slot: number): Partial<LeagueSetup> {
  // From the usual lineup, not the last league's: Sleeper's answer has the quarterback
  // lineup, flex spots (all kinds), bench and whether there is a kicker, nothing more.
  const slots = withSlots(cleanSlots(undefined), {
    lineup: l.lineup,
    flex: l.flex,
    bench: l.bench,
  });
  return {
    source: { kind: "sleeper", id },
    platform: "sleeper",
    teams: fitTeams(l.teams),
    scoring: l.scoring,
    scoringChecked: true,
    tePremium: l.tePremium,
    passTd: 4,
    auction: l.draftType === "auction",
    budget: l.budget,
    slot: l.slot !== null && l.slot > 0 ? Math.min(l.slot, fitTeams(l.teams)) : slot,
    slots: l.kicker ? slots : { ...slots, K: 0 },
  };
}

function SleeperFill(props: LeagueBarProps & { readonly set: (p: Partial<LeagueSetup>) => void }) {
  const { storage, set } = props;
  const [link, setLink] = useState("");
  const [user, setUser] = useState(() => savedUser(storage));
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const fill = async (): Promise<void> => {
    const id = leagueIdFrom(link);
    if (id === null) {
      setMessage("That isn't a Sleeper league link or number.");
      return;
    }
    if (!/^[A-Za-z0-9_]{1,40}$/.test(user.trim())) {
      setMessage("Type your Sleeper username.");
      return;
    }
    setBusy(true);
    setMessage("");
    const answer = await readLeague(
      props.fetch as KeepersFetch,
      props.serverUrl,
      props.token,
      id,
      user,
      0,
    );
    setBusy(false);
    if (answer.kind !== "ok") {
      setMessage(failureWords(answer));
      return;
    }
    try {
      storage.setItem(USER_KEY, user.trim());
    } catch {
      // The username is only a convenience.
    }
    set(sleeperSetup(answer.value.league, id, props.setup.slot));
    setMessage(
      `${sizeNote(answer.value.league.teams)}Filled in from your Sleeper league. Sleeper doesn't say how many RB, WR and TE start or what a passing touchdown pays: check those (4 points and the usual 2 RB, 2 WR, 1 TE are used).`,
    );
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void fill();
      }}
    >
      <label>
        Sleeper league link
        <input value={link} onInput={(e) => setLink(e.currentTarget.value)} autoComplete="off" />
      </label>
      <label>
        Your Sleeper username
        <input value={user} onInput={(e) => setUser(e.currentTarget.value)} autoComplete="off" />
      </label>
      <button type="submit" class="ot-btn" disabled={busy}>
        {busy ? "Reading…" : "Fill in from Sleeper"}
      </button>
      {message === "" ? null : (
        <p class="ots-league-note" role="status">
          {message}
        </p>
      )}
    </form>
  );
}

function EspnFill(props: LeagueBarProps & { readonly set: (p: Partial<LeagueSetup>) => void }) {
  const [leagues, setLeagues] = useState<readonly EspnLeagueKept[]>([]);
  const [note, setNote] = useState("");
  useEffect(() => {
    let live = true;
    void loadEspnLeagues(props.fetch as LeagueFetch, props.serverUrl, props.token).then((got) => {
      if (live && got.kind === "ok") setLeagues(got.leagues);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.token]);
  const usable = leagues.filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
  if (usable.length === 0) return null;
  return (
    <div class="ots-league-espn">
      {usable.map((league) => (
        <button
          type="button"
          class="ot-btn"
          key={league.leagueId}
          onClick={() => {
            setNote(league.teams === null ? "" : sizeNote(league.teams));
            props.set({
              source: { kind: "espn", id: league.leagueId },
              platform: "espn",
              teams: league.teams === null ? props.setup.teams : fitTeams(league.teams),
              // ESPN's scoring isn't in what the extension reads: never guessed silently.
              scoringChecked: false,
              ...(Object.keys(league.slots).length > 0 ? { slots: league.slots } : {}),
            });
          }}
        >
          Use ESPN league {league.leagueId}
          {league.teams === null ? "" : ` (${league.teams} teams)`}
        </button>
      ))}
      {note === "" ? null : (
        <p class="ots-league-note" role="status">
          {note}
        </p>
      )}
    </div>
  );
}

export function LeagueBar(props: LeagueBarProps): JSX.Element {
  const [open, setOpen] = useState(false);
  const set = useSetup(props);
  const { setup } = props;
  const from =
    setup.source.kind === "typed"
      ? ""
      : setup.source.kind === "sleeper"
        ? ` · Sleeper league ${setup.source.id}`
        : ` · ESPN league ${setup.source.id}`;
  return (
    <section class="ots-league" aria-label="Your league">
      <div class="ots-league-line">
        <div>
          <strong>Your league</strong>
          <span>
            {describeSetup(setup)}
            {from}
          </span>
        </div>
        <button type="button" class="ot-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Done" : "Change"}
        </button>
      </div>
      {setup.scoringChecked || open ? null : (
        <p class="ots-league-note">
          ESPN's scoring isn't read from your league. Open Change and check it.
        </p>
      )}
      {props.note === undefined ? null : <p class="ots-league-note">{props.note}</p>}
      {open ? (
        <>
          {setup.scoringChecked ? null : (
            <div class="ots-league-fill">
              <p class="ots-league-note" role="status">
                ESPN's scoring isn't read from your league. Choose it below, or confirm it.
              </p>
              <button type="button" class="ot-btn" onClick={() => set({ scoringChecked: true })}>
                {scoringWords(setup.scoring)} is right
              </button>
            </div>
          )}
          <Fields {...props} set={set} />
          <div class="ots-league-fill">
            <strong class="ots-league-note">Fill in from a league</strong>
            <EspnFill {...props} set={set} />
            <SleeperFill {...props} set={set} />
          </div>
        </>
      ) : null}
    </section>
  );
}
