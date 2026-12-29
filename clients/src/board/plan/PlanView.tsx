/** My plan (#2712): for each round, whom the person hopes to take and who comes next. It is
 * their own writing, shown back to them: nothing here is advice. */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer, PlanPlayer, PlanRound } from "../../core/api.gen";
import { listTag } from "../../core/my-list";
import { loadDraftDay } from "../../league/draft-day";
import { SLEEPER_USER_KEY } from "../../site/league-link";
import type { LeagueSetup } from "../../site/league-setup";
import type { TextStore } from "../../dashboard/remembered";
import type { NoteActions } from "../views";
import type { PlanServer } from "./load";
import {
  alsoIn,
  CHOICES,
  lastsUntil,
  leagueKey,
  NOTE_LIMIT,
  planned,
  planRows,
  roundOf,
  rowTitle,
  spotWords,
  withRound,
  type PlanRow,
} from "./model";
import { usePlan } from "./use-plan";

export interface PlanViewProps {
  readonly board: BoardOut;
  readonly setup: LeagueSetup;
  readonly notes: NoteActions;
  readonly server: PlanServer;
  readonly storage: TextStore;
}

/** The person's picks as Sleeper has them, traded ones counted; `undefined` until then. */
function useOwnPicks(props: PlanViewProps): readonly number[] | undefined {
  const { setup, server, storage } = props;
  const [own, setOwn] = useState<{ id: string; picks: readonly number[] }>();
  const id = setup.source.kind === "sleeper" ? setup.source.id : "";
  useEffect(() => {
    const user = storage.getItem(SLEEPER_USER_KEY) ?? "";
    if (id === "" || user === "") return;
    let open = true;
    const league = { kind: "sleeper" as const, id, user };
    void loadDraftDay({ ...server, storage, now: Date.now, league }).then((day) => {
      if (open && day?.myPicks !== undefined) setOwn({ id, picks: day.myPicks });
    });
    return () => void (open = false);
  }, [id, server.serverUrl, server.token]);
  return own?.id === id ? own.picks : undefined;
}

export function PlanView(props: PlanViewProps): JSX.Element {
  const { board, setup, notes, server } = props;
  const plan = usePlan(server, leagueKey(setup.source));
  const own = useOwnPicks(props);
  const rows = useMemo(() => planRows(setup, own), [setup, own]);
  const list = useMemo(
    () => board.players.filter((p) => listTag(notes.byId, p.playerId) !== null),
    [board, notes.byId],
  );
  if (setup.auction)
    return (
      <Section>
        <p>
          An auction has no picks to plan. <a href="/app/cheatsheet/">See the price list.</a>
        </p>
      </Section>
    );
  const { rounds } = plan;
  const moved = spotWords(plan.madeFor, setup.slot);
  return (
    <Section>
      <p>
        Your own plan: up to {CHOICES} players a round, first choice first. It changes no advice.
      </p>
      {setup.slot === 0 && <p>Set your draft spot above to see your pick numbers.</p>}
      {moved !== null && <p>{moved} The plan stays.</p>}
      <p role="status" class="otd-problem">
        {plan.said}
      </p>
      {rounds === null ? (
        plan.said === "" && <p role="status">Reading your plan…</p>
      ) : (
        <ol class="otbp-rounds">
          {rows.map((row) => (
            <Round
              key={row.round}
              row={row}
              rounds={rounds}
              board={board}
              list={list}
              onChange={(next) => void plan.change(withRound(rounds, next), setup.slot)}
            />
          ))}
        </ol>
      )}
    </Section>
  );
}

function Section({
  children,
}: {
  readonly children: JSX.Element | (JSX.Element | false)[] | null;
}) {
  return (
    <section class="ots-card otb-section" data-plain="true" aria-labelledby="otbp-title">
      <h2 id="otbp-title">My plan</h2>
      {children}
    </section>
  );
}

interface RoundProps {
  readonly row: PlanRow;
  readonly rounds: readonly PlanRound[];
  readonly board: BoardOut;
  readonly list: readonly BoardPlayer[];
  readonly onChange: (round: PlanRound) => void;
}

function Round(props: RoundProps): JSX.Element {
  const { row, rounds, onChange } = props;
  const mine = roundOf(rounds, row.round);
  const players = mine.players ?? [];
  const set = (next: readonly PlanPlayer[]): void => onChange({ ...mine, players: [...next] });
  const title = rowTitle(row);
  return (
    <li class="otbp-round">
      <h3>{title}</h3>
      {players.length > 0 && (
        <Choices players={players} rounds={rounds} round={row.round} onSet={set} />
      )}
      {players.length < CHOICES && (
        <Add {...props} players={players} title={title} onAdd={(p) => set([...players, p])} />
      )}
      <input
        class="otbp-note"
        type="text"
        maxLength={NOTE_LIMIT}
        aria-label={`Note for ${title}`}
        placeholder="Note"
        value={mine.note ?? ""}
        onChange={(e) => onChange({ ...mine, note: e.currentTarget.value.trim() })}
      />
    </li>
  );
}

function Choices(props: {
  readonly players: readonly PlanPlayer[];
  readonly rounds: readonly PlanRound[];
  readonly round: number;
  readonly onSet: (players: readonly PlanPlayer[]) => void;
}): JSX.Element {
  const { players, onSet } = props;
  const up = (i: number): void => {
    const [before, after] = [players.slice(0, i - 1), players.slice(i + 1)];
    onSet([...before, ...players.slice(i, i + 1), ...players.slice(i - 1, i), ...after]);
  };
  return (
    <ol class="otbp-choices">
      {players.map((p, i) => {
        const twice = alsoIn(props.rounds, props.round, p.playerId);
        return (
          <li key={p.playerId}>
            <span>
              <strong>{p.name}</strong> {[p.position, p.team].filter(Boolean).join(" · ")}
              {twice.length > 0 && <span> (also round {twice.join(", ")})</span>}
            </span>
            {i > 0 && (
              <button type="button" aria-label={`Move ${p.name} up`} onClick={() => up(i)}>
                Up
              </button>
            )}
            <button
              type="button"
              aria-label={`Remove ${p.name}`}
              onClick={() => onSet(players.filter((other) => other !== p))}
            >
              Remove
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** Search every player; an empty round also offers who from the list usually lasts. */
function Add(
  props: RoundProps & {
    readonly players: readonly PlanPlayer[];
    readonly title: string;
    readonly onAdd: (player: PlanPlayer) => void;
  },
): JSX.Element {
  const [typed, setTyped] = useState("");
  const taken = new Set(props.players.map((p) => p.playerId));
  const wanted = typed.trim().toLowerCase();
  const found =
    wanted.length < 2
      ? []
      : props.board.players
          .filter((p) => !taken.has(p.playerId) && p.name.toLowerCase().includes(wanted))
          .slice(0, 5);
  const pick = props.row.picks?.[0];
  const lasts =
    props.players.length === 0 && pick !== undefined ? lastsUntil(props.list, pick) : [];
  const add = (p: BoardPlayer): void => {
    setTyped("");
    props.onAdd(planned(p));
  };
  return (
    <div class="otbp-add">
      <input
        type="search"
        aria-label={`Add a player to ${props.title}`}
        placeholder="Add a player"
        value={typed}
        onInput={(e) => setTyped(e.currentTarget.value)}
      />
      <Offered players={found} onAdd={add} />
      {lasts.length > 0 && (
        <details>
          <summary>Who from your list usually lasts until here</summary>
          <Offered players={lasts} onAdd={add} />
        </details>
      )}
    </div>
  );
}

function Offered(props: {
  readonly players: readonly BoardPlayer[];
  readonly onAdd: (player: BoardPlayer) => void;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <ul class="otbp-found">
      {props.players.map((p) => (
        <li key={p.playerId}>
          <button type="button" onClick={() => props.onAdd(p)}>
            {p.name} <span>{[p.position, p.team].filter(Boolean).join(" · ")}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
