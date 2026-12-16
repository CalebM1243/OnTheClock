/** The practice page's board: who is on the clock, the players left, the picks made. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import {
  makePick,
  playersLeft,
  type Client,
  type PracticePick,
  type PracticePlayer,
  type PracticeState,
} from "./load";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
const SEARCH_WAIT_MS = 250;

function Status({ draft }: { readonly draft: PracticeState }): JSX.Element {
  if (draft.complete) {
    return (
      <div class="otp-status otp-done" role="status">
        Draft complete. Your grade and season odds are on the panel's Report tab.
      </div>
    );
  }
  const clock = draft.clock;
  const where =
    clock === null ? "" : `Round ${clock.round}, pick ${clock.roundPick} (${clock.pickNo} overall)`;
  return draft.yourTurn ? (
    <div class="otp-status otp-yours" role="status">
      <strong>You're on the clock.</strong> {where}
    </div>
  ) : (
    <div class="otp-status" role="status">
      {draft.clockTeam ?? "Another team"} is picking. {where}
    </div>
  );
}

function usePlayers(
  api: Client,
  draft: PracticeState,
  query: string,
  position: string | null,
): [readonly PracticePlayer[], string | null] {
  const [players, setPlayers] = useState<readonly PracticePlayer[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(
      () => {
        void playersLeft(api, draft.draftId, query, position).then((answer) => {
          if (!live) return;
          if (answer.ok) {
            setPlayers(answer.value);
            setProblem(null);
          } else setProblem(answer.message);
        });
      },
      query === "" ? 0 : SEARCH_WAIT_MS,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [api, draft.draftId, draft.picksMade, query, position]);
  return [players, problem];
}

function PlayerList(props: {
  readonly players: readonly PracticePlayer[];
  readonly canPick: boolean;
  readonly onPick: (player: PracticePlayer) => void;
}): JSX.Element {
  if (props.players.length === 0) return <p class="otp-empty">Nobody left that matches.</p>;
  return (
    <ol class="otp-players" aria-label="Players left">
      {props.players.map((player) => (
        <li key={player.playerId}>
          <span class="otp-pos" data-pos={player.position ?? ""}>
            {player.position ?? "?"}
          </span>
          <span class="otp-name">
            {player.name}
            <small>
              {[player.nflTeam, `ADP ${player.adp.toFixed(1)}`].filter(Boolean).join(" · ")}
            </small>
          </span>
          <button
            type="button"
            disabled={!props.canPick}
            onClick={() => props.onPick(player)}
            aria-label={`Draft ${player.name}`}
          >
            Draft
          </button>
        </li>
      ))}
    </ol>
  );
}

function Picks(props: {
  readonly title: string;
  readonly picks: readonly PracticePick[];
  readonly teams: number;
}): JSX.Element | null {
  if (props.picks.length === 0) return null;
  return (
    <section class="otp-picks" aria-label={props.title}>
      <h2>{props.title}</h2>
      <ol>
        {props.picks.map((pick) => (
          <li key={pick.pickNo} class={pick.isYou ? "otp-me" : ""}>
            <span class="otp-no" title={`Pick ${pick.pickNo} overall`}>
              {pick.round}.{String(pick.pickNo - (pick.round - 1) * props.teams).padStart(2, "0")}
            </span>
            <span class="otp-pos" data-pos={pick.position ?? ""}>
              {pick.position ?? "?"}
            </span>
            <span class="otp-name">
              {pick.name}
              <small>{pick.team}</small>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Board(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onChange: (draft: PracticeState) => void;
  readonly onNew: () => void;
}): JSX.Element {
  const { api, draft } = props;
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [players, listProblem] = usePlayers(api, draft, query, position);
  const pick = async (player: PracticePlayer): Promise<void> => {
    setBusy(true);
    setProblem(null);
    const answer = await makePick(api, draft.draftId, player.playerId);
    setBusy(false);
    if (answer.ok) props.onChange(answer.value);
    else setProblem(answer.message);
  };
  return (
    <section class="otp-board" aria-label="Practice draft">
      <header class="otp-head">
        <h1>Practice draft</h1>
        <button type="button" class="otp-secondary" onClick={props.onNew}>
          New draft
        </button>
      </header>
      <Status draft={draft} />
      {draft.notes.map((note) => (
        <p class="otp-note" key={note}>
          {note}
        </p>
      ))}
      {problem === null && listProblem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem ?? listProblem}
        </div>
      )}
      {draft.complete ? null : (
        <>
          <div class="otp-filters">
            <input
              type="search"
              value={query}
              placeholder="Search players"
              aria-label="Search players"
              onInput={(e) => setQuery(e.currentTarget.value)}
              autocomplete="off"
              spellcheck={false}
            />
            <div class="otp-chips" role="group" aria-label="Position">
              {[null, ...POSITIONS].map((p) => (
                <button
                  type="button"
                  key={p ?? "all"}
                  aria-pressed={position === p}
                  onClick={() => setPosition(p)}
                >
                  {p ?? "All"}
                </button>
              ))}
            </div>
          </div>
          <PlayerList
            players={players}
            canPick={draft.yourTurn && !busy}
            onPick={(p) => void pick(p)}
          />
        </>
      )}
      <Picks title="Your team" picks={draft.mine} teams={draft.teams} />
      <Picks title="Latest picks" picks={[...draft.recent].reverse()} teams={draft.teams} />
    </section>
  );
}
