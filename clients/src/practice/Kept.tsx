/** The league's kept players as its practice draft will have them, and the ones typed in
 * over its list (#2111). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FoundPlayer } from "../core/api.gen";
import { Pic } from "../ui/pics";
import { Pos } from "../ui/words";
import { MIN_LETTERS, searchPlayers, type TypedKept } from "./kept-typed";
import type { Client, KeptPlayer, Team } from "./load";

const NONE_YET = "none";

/** What a setup knows of a league's kept players. */
export interface KeptLeague {
  readonly kept: readonly KeptPlayer[];
  readonly teams: readonly Team[];
  readonly mine: string | null;
  readonly rounds: number;
  readonly keeperLeague: boolean;
}

/** "Kept players: 9 of your league's are in." */
function said(count: number, without: boolean): string {
  if (without) return "Kept players are left in the draft.";
  if (count === 0) return "Kept players: none are in yet.";
  return `Kept players: ${count} of your league's ${count === 1 ? "is" : "are"} in.`;
}

/** Whose he is and what he costs. */
function cost(
  team: string,
  round: number | null | undefined,
  teams: readonly Team[],
  mine: string | null,
): string {
  const whose = team === mine ? "Yours" : (teams.find((t) => t.teamId === team)?.name ?? "");
  const pick = typeof round === "number" ? `round ${round}` : "no pick";
  return whose === "" ? pick : `${whose}, ${pick}`;
}

interface Row {
  readonly player: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  readonly words: string;
  /** Typed in, or the league's own. */
  readonly typed: boolean;
}

/** The league's list with what was typed over it: the person's own first. */
function rowsOf(league: KeptLeague, typed: readonly TypedKept[]): Row[] {
  const { teams, mine } = league;
  const over = new Set(typed.map((t) => t.player));
  const listed = league.kept
    .filter((k) => !over.has(k.playerId))
    .map((k) => ({
      player: k.playerId,
      name: k.name,
      position: k.position,
      team: k.teamId,
      words: cost(k.teamId, k.round, teams, mine),
      typed: false,
    }));
  const own = typed.map((t) => ({
    player: t.player,
    name: t.name,
    position: t.position,
    team: t.team,
    words:
      t.team === null
        ? "left in the draft"
        : cost(t.team, t.round, teams, mine) + (t.fromKeepers ? ", from your Keepers page" : ""),
    typed: true,
  }));
  return [...own, ...listed].sort((a, b) => Number(b.team === mine) - Number(a.team === mine));
}

function Rows(props: {
  readonly rows: readonly Row[];
  readonly typed: readonly TypedKept[];
  readonly onTyped: (list: readonly TypedKept[]) => void;
}): JSX.Element {
  const { typed, onTyped } = props;
  const change = (row: Row): void => {
    if (row.typed) onTyped(typed.filter((t) => t.player !== row.player));
    else {
      const { player, name, position } = row;
      onTyped([...typed, { player, name, position, team: null, round: null }]);
    }
  };
  return (
    <ul>
      {props.rows.map((row) => {
        const action = !row.typed ? "Leave in" : row.team === null ? "Keep" : "Remove";
        return (
          <li key={row.player}>
            <Pos position={row.position} />
            <b>
              <Pic size="s" player={{ ...row, playerId: row.player, team: null }} />
              {row.name}
            </b>
            <span>{row.words}</span>
            <button type="button" aria-label={`${action} ${row.name}`} onClick={() => change(row)}>
              {action}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Players by name, a moment after the typing stops. */
function useSearch(api: Client, text: string): readonly FoundPlayer[] | null {
  const [found, setFound] = useState<readonly FoundPlayer[] | null>([]);
  useEffect(() => {
    const query = text.trim();
    let live = true;
    setFound([]);
    if (query.length < MIN_LETTERS) return;
    const wait = setTimeout(() => {
      void searchPlayers(api, query).then((answer) => live && setFound(answer));
    }, 250);
    return () => {
      live = false;
      clearTimeout(wait);
    };
  }, [api, text]);
  return found;
}

function Picker(props: {
  readonly label: string;
  readonly value: string;
  readonly options: readonly (readonly [string, string])[];
  readonly onChange: (value: string) => void;
}): JSX.Element {
  return (
    <label class="otp-kept-pick">
      {props.label}
      <select value={props.value} onChange={(e) => props.onChange(e.currentTarget.value)}>
        {props.options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Whose, which round, then the player: one tap on a name adds him. */
function Add(props: {
  readonly api: Client;
  readonly league: KeptLeague;
  readonly taken: ReadonlySet<string>;
  readonly onAdd: (one: TypedKept) => void;
}): JSX.Element {
  const { league } = props;
  const [chosen, setTeam] = useState<string | null>(null);
  const [round, setRound] = useState("1");
  const [text, setText] = useState("");
  const found = useSearch(props.api, text);
  const team = chosen ?? league.mine ?? league.teams[0]?.teamId ?? "";
  const rounds = Array.from({ length: league.rounds }, (_, i) => `${i + 1}`);
  const add = (player: FoundPlayer): void => {
    const costs = round === NONE_YET ? null : Number(round);
    const { playerId, name, position } = player;
    props.onAdd({ player: playerId, name, position, team, round: costs });
    setText("");
  };
  return (
    <fieldset class="otp-kept-add">
      <legend>Add a kept player</legend>
      <Picker
        label="Whose"
        value={team}
        options={league.teams.map((t) => [t.teamId, t.name])}
        onChange={setTeam}
      />
      <Picker
        label="Round he costs"
        value={round}
        options={[...rounds.map((r) => [r, r] as const), [NONE_YET, "No pick"]]}
        onChange={setRound}
      />
      <label class="otp-kept-pick">
        Player's name
        <input
          type="search"
          value={text}
          autocomplete="off"
          maxLength={40}
          onInput={(e) => setText(e.currentTarget.value)}
        />
      </label>
      {found === null ? <p role="status">The search didn't work. Try again.</p> : null}
      <ul>
        {(found ?? [])
          .filter((p) => !props.taken.has(p.playerId))
          .map((p) => (
            <li key={p.playerId}>
              <button type="button" onClick={() => add(p)}>
                <Pos position={p.position} />
                <Pic size="s" player={p} />
                {p.name} <small>{p.team}</small>
              </button>
            </li>
          ))}
      </ul>
    </fieldset>
  );
}

export function KeptPlayers(props: {
  readonly api: Client;
  readonly league: KeptLeague;
  readonly typed: readonly TypedKept[];
  readonly onTyped: (list: readonly TypedKept[]) => void;
  readonly without: boolean;
  readonly onWithout: (without: boolean) => void;
  /** A real draft entered by hand: its kept players can't be left in it. */
  readonly byHand?: boolean;
}): JSX.Element | null {
  const { league, typed, onTyped } = props;
  const without = props.without && props.byHand !== true;
  if (!league.keeperLeague && league.kept.length === 0 && typed.length === 0) return null;
  const rows = rowsOf(league, typed);
  const count = rows.filter((row) => row.team !== null).length;
  return (
    <div class="otp-kept">
      <p class="otp-note" role="status">
        {said(count, without)}
      </p>
      {without ? null : (
        <details>
          <summary>See or change them</summary>
          <Rows rows={rows} typed={typed} onTyped={onTyped} />
          {league.rounds > 0 && league.teams.length > 0 ? (
            <Add
              api={props.api}
              league={league}
              taken={new Set(rows.filter((r) => r.team !== null).map((r) => r.player))}
              onAdd={(one) => onTyped([...typed.filter((t) => t.player !== one.player), one])}
            />
          ) : null}
        </details>
      )}
      {league.kept.length > 0 && props.byHand !== true ? (
        <label>
          <input
            type="checkbox"
            checked={without}
            onChange={(event) => props.onWithout(event.currentTarget.checked)}
          />
          Practice without them
        </label>
      ) : null}
    </div>
  );
}
