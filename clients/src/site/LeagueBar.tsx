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
import { leagueIdFrom, readLeague, type KeepersFetch } from "../keepers/load";
import { loadEspnLeagues, type LeagueFetch } from "../league/load";
import {
  benchOf,
  cleanSetup,
  describeSetup,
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

const SLOT_MAX = 20;

function useSetup(props: LeagueBarProps): (patch: Partial<LeagueSetup>) => void {
  return (patch) => {
    const next = { ...props.setup, ...patch };
    const teams = Math.max(2, Math.min(20, next.teams));
    const merged = cleanSetup({ ...next, teams, slot: Math.max(1, next.slot) }, props.setup);
    saveSetup(props.storage, merged);
    props.onChange(merged);
  };
}

function number(text: string, fallback: number): number {
  const n = Number(text);
  return Number.isFinite(n) && text.trim() !== "" ? Math.round(n) : fallback;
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
      <label>
        Teams
        <input
          type="number"
          inputMode="numeric"
          min={2}
          max={20}
          value={setup.teams}
          onInput={(e) => set({ teams: number(e.currentTarget.value, setup.teams) })}
        />
      </label>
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
      <label>
        Flex spots
        <input
          type="number"
          inputMode="numeric"
          min={0}
          max={3}
          value={flexOf(setup.slots)}
          onInput={(e) =>
            set({
              slots: withSlots(setup.slots, {
                flex: Math.max(0, Math.min(3, number(e.currentTarget.value, 0))),
              }),
            })
          }
        />
      </label>
      <label>
        Bench
        <input
          type="number"
          inputMode="numeric"
          min={0}
          max={30}
          value={benchOf(setup.slots)}
          onInput={(e) =>
            set({
              slots: withSlots(setup.slots, {
                bench: Math.max(0, Math.min(30, number(e.currentTarget.value, 0))),
              }),
            })
          }
        />
      </label>
    </>
  );
}

function DraftFields(props: LeagueBarProps & Setter) {
  const { setup, set } = props;
  return (
    <>
      <label>
        Your draft spot
        <input
          type="number"
          inputMode="numeric"
          min={1}
          max={Math.min(SLOT_MAX, setup.teams)}
          value={setup.slot}
          onInput={(e) => set({ slot: number(e.currentTarget.value, setup.slot) })}
        />
      </label>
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
      <label>
        TE premium
        <input
          type="number"
          inputMode="decimal"
          min={0}
          max={2}
          step={0.25}
          value={setup.tePremium}
          onInput={(e) => {
            const n = Number(e.currentTarget.value);
            if (Number.isFinite(n) && n >= 0 && n <= 2) set({ tePremium: n });
          }}
        />
      </label>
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
function SleeperFill(props: LeagueBarProps & { readonly set: (p: Partial<LeagueSetup>) => void }) {
  const { storage, set } = props;
  const [link, setLink] = useState("");
  const [user, setUser] = useState(() => storage.getItem(USER_KEY) ?? "");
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
    const l = answer.value.league;
    set({
      source: { kind: "sleeper", id },
      platform: "sleeper",
      teams: l.teams,
      scoring: l.scoring,
      scoringChecked: true,
      tePremium: l.tePremium,
      auction: l.draftType === "auction",
      budget: l.budget,
      slot: l.slot ?? props.setup.slot,
      slots: withSlots(l.kicker ? props.setup.slots : { ...props.setup.slots, K: 0, DEF: 0 }, {
        lineup: l.lineup,
        flex: l.flex,
        bench: l.bench,
      }),
    });
    setMessage("Filled in from your Sleeper league.");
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
          onClick={() =>
            props.set({
              source: { kind: "espn", id: league.leagueId },
              platform: "espn",
              teams: league.teams ?? props.setup.teams,
              // ESPN's scoring isn't in what the extension reads: never guessed silently.
              scoringChecked: false,
              ...(Object.keys(league.slots).length > 0 ? { slots: league.slots } : {}),
            })
          }
        >
          Use ESPN league {league.leagueId}
          {league.teams === null ? "" : ` (${league.teams} teams)`}
        </button>
      ))}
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
        <button
          type="button"
          class="ot-btn"
          aria-expanded={open}
          onClick={() => {
            if (open && !setup.scoringChecked) set({ scoringChecked: true });
            setOpen(!open);
          }}
        >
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
