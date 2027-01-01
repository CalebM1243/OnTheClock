/**
 * One side of a trade on "Check a trade": a card with the team, the players chosen (picture,
 * name, number, a remove button) and "Add a player", which opens the team's roster as a wall
 * of faces with a search field and closes again after Done. While nothing is chosen, a side
 * may show its roster from the start. Choosing and removing only change the picks.
 */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { PlayerMeta } from "../ui/PlayerMeta";
import { Pic } from "./pics";
import { plural } from "./plural";
import type { NamedPlayer } from "./trade-load";
import { DEADLINE_PASSED, deadlineNotice } from "./TradeAnalyzer";
import { teamNumber } from "./TradePieces";
import { FINDABLE } from "./TradeTheirLoss";

export interface TeamCardProps {
  readonly title: string;
  /** The first card: its heading is the page's own. */
  readonly first?: boolean;
  /** Show the roster without being asked, while nothing is chosen on either side. */
  readonly fromStart: boolean;
  /** Nobody is chosen on either side. */
  readonly nothing: boolean;
  /** Counts the trades filled in from an idea: each closes the rosters. */
  readonly filled: number;
  /** On a phone: counts the times the other side was opened, each folding this one once it
   * has its players; and this side's own opening, to say so. */
  readonly fold?: number | undefined;
  readonly onOpen?: (() => void) | undefined;
  /** Said under "Add a player" while this side has nobody. */
  readonly hint?: string | undefined;
  readonly league: TradeLeagueOut;
  readonly team: TradeTeamOut | undefined;
  readonly exclude: string | null;
  readonly gives: ReadonlySet<string>;
  readonly onTeam: (id: string) => void;
  readonly onGives: (next: ReadonlySet<string>) => void;
  /** Given on the side that can look through the whole league (#1608): chooses a player of
   * another team, and his team with him. */
  readonly onTake?: ((teamId: string, playerId: string) => void) | undefined;
  /** To "Teams", offered above this side while it is empty. */
  readonly onAsk?: (() => void) | null | undefined;
  /** Ask for offers for one player; null while ideas aren't shown. */
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly named: NamedPlayer | null;
  /** A third team already taken, not offered here. */
  readonly also?: string | undefined;
  /** In a three-team trade: where a chosen player goes, and the tap that moves him. */
  readonly goes?: ((player: TradePlayerOut) => Goes) | undefined;
}

export interface Goes {
  readonly to: string;
  /** The team a tap sends him to instead. */
  readonly other: string;
  readonly move: () => void;
}

/** Whether this side's roster is open, and how it got there. */
function useWall(props: TeamCardProps) {
  const { fromStart, nothing, filled, gives } = props;
  // "start": shown without being asked, so it takes no focus; "tapped": the person opened it.
  const [wall, setWall] = useState<"start" | "tapped" | null>(
    fromStart && nothing ? "start" : null,
  );
  const add = useRef<HTMLButtonElement>(null);
  const closed = useRef(false);
  useEffect(() => {
    if (fromStart && nothing) setWall((w) => w ?? "start");
  }, [fromStart, nothing]);
  useEffect(() => {
    if (filled > 0) setWall(null);
  }, [filled]);
  useEffect(() => {
    if ((props.fold ?? 0) > 0 && gives.size > 0) setWall(null);
  }, [props.fold]);
  useEffect(() => {
    if (closed.current && wall === null) add.current?.focus();
    closed.current = false;
  }, [wall]);
  return { wall, setWall, add, closed };
}

export function TeamCard(props: TeamCardProps): JSX.Element {
  const { team, gives, league, nothing } = props;
  const { wall, setWall, add, closed } = useWall(props);
  // What a choice from another team changed, for a screen reader.
  const [said, setSaid] = useState("");
  const take = (from: TradeTeamOut, player: TradePlayerOut): void => {
    setSaid(`${props.title}: ${teamName(from)}. ${player.name} chosen.`);
    props.onTake?.(from.teamId, player.playerId);
  };
  // A roster shown from the start has nothing to be done with until someone is chosen.
  const done =
    wall === "tapped" || !nothing
      ? (): void => {
          closed.current = true;
          setWall(null);
        }
      : null;
  const toggle = (id: string): void => {
    const next = new Set(gives);
    if (next.has(id)) next.delete(id);
    else if (next.size < league.maxPlayers) next.add(id);
    props.onGives(next);
  };
  const chosen = (team?.players ?? []).filter((p) => gives.has(p.playerId));
  const hint = chosen.length === 0 ? (props.hint ?? null) : null;
  const id = `otl-side-${props.title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section class="ots-card otl-trade-team" aria-labelledby={id}>
      <TeamHead {...props} id={id} />
      <AskTeams onAsk={props.onAsk} />
      {wall !== null ? (
        <Roster
          {...props}
          onToggle={toggle}
          onPick={take}
          onDone={done}
          takeFocus={wall === "tapped"}
        />
      ) : (
        <>
          <Chosen {...props} players={chosen} onRemove={toggle} />
          <button
            ref={add}
            type="button"
            class={chosen.length === 0 ? "otl-add otl-add-first" : "otl-add"}
            aria-label={`Add a player: ${props.title}`}
            aria-describedby={hint !== null ? `${id}-hint` : undefined}
            onClick={() => {
              setWall("tapped");
              props.onOpen?.();
            }}
          >
            <span class="otl-add-mark" aria-hidden="true">
              <Icon name="plus" />
            </span>
            Add a player
          </button>
          {hint !== null && (
            <p class="otl-add-hint" id={`${id}-hint`}>
              {hint}
            </p>
          )}
        </>
      )}
      <p class="otl-sr" role="status">
        {said}
      </p>
    </section>
  );
}

/** To "Teams", for someone who doesn't know whom to ask. */
function AskTeams(props: { readonly onAsk: (() => void) | null | undefined }): JSX.Element | null {
  if (props.onAsk === undefined || props.onAsk === null) return null;
  return (
    <button type="button" class="otl-loss-find" onClick={props.onAsk}>
      Not sure whom to ask? See every team's strong and thin spots
    </button>
  );
}

/** Whose side it is: the team's disc, what it does in the trade, and its name as a list to
 * pick another team from. */
function TeamHead(props: TeamCardProps & { readonly id: string }): JSX.Element {
  const { team, league } = props;
  // Once no trade can be made, who trades often no longer matters (#3006).
  const over = league.tradesOff === true || deadlineNotice(league, Date.now()) === DEADLINE_PASSED;
  const tendency = team === undefined || team.mine || over ? null : (team.tendency ?? null);
  return (
    <div class="otl-side-top">
      {team !== undefined && (
        <TeamDisc team={teamNumber(team.teamId)} name={team.label} mine={team.mine} />
      )}
      <div class="otl-side-words">
        <h2
          id={props.id}
          tabIndex={-1}
          {...(props.first === true ? { "data-page-heading": "" } : {})}
        >
          {props.title}
        </h2>
        <label>
          <span class="otl-sr">{props.title}: team</span>
          <select value={team?.teamId ?? ""} onChange={(e) => props.onTeam(e.currentTarget.value)}>
            {league.teams
              .filter((t) => t.teamId !== props.exclude && t.teamId !== props.also)
              .map((t) => (
                <option key={t.teamId} value={t.teamId}>
                  {teamName(t)}
                </option>
              ))}
          </select>
        </label>
        {tendency !== null && <p class="otl-team-sub">{tendency}</p>}
      </div>
    </div>
  );
}

export function teamName(team: TradeTeamOut): string {
  // Before week 1, and in a league without matchups, a record says nothing.
  const record = team.record === "0-0" ? "" : ` · ${team.record}`;
  return `${team.label}${team.mine ? " (you)" : ""}${record}`;
}

function Chosen(
  props: TeamCardProps & {
    readonly players: readonly TradePlayerOut[];
    readonly onRemove: (id: string) => void;
  },
): JSX.Element | null {
  const { team, onFind, goes } = props;
  if (props.players.length === 0) return null;
  return (
    <ul class="otl-chosen">
      {props.players.map((p) => (
        <li key={p.playerId} class="ot-taps">
          <Tap player={p} />
          <span class="otl-tface-words">
            <strong>{p.name}</strong>{" "}
            <PlayerMeta
              player={{ ...p, injury: status(p, team?.reserve?.includes(p.playerId) === true) }}
            />
          </span>
          {p.unrated === true ? (
            <span class="otl-fig-under">not rated</span>
          ) : (
            <span class="otl-fig">
              <span class="otl-fig-num">{p.rosPoints.toFixed(0)}</span>{" "}
              <span class="otl-fig-under">pts</span>
            </span>
          )}
          <button
            type="button"
            class="otl-remove"
            aria-label={`Remove ${p.name}`}
            onClick={() => props.onRemove(p.playerId)}
          >
            <Icon name="x" />
          </button>
          {goes !== undefined && <GoesTo player={p} goes={goes(p)} />}
          {onFind !== null && FINDABLE.has(p.position ?? "") && team !== undefined && (
            <FindButton
              player={p}
              kind={team.mine ? "give" : "get"}
              active={props.named?.playerId === p.playerId}
              onFind={onFind}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

/** "to Team 5", under a chosen player of a three-team trade. */
function GoesTo(props: { readonly player: TradePlayerOut; readonly goes: Goes }): JSX.Element {
  const { to, other, move } = props.goes;
  return (
    <button
      type="button"
      class="otl-find-offers"
      aria-label={`to ${to}. Send ${props.player.name} to ${other} instead`}
      onClick={move}
    >
      to {to}
      <Icon name="arrow-left-right" />
    </button>
  );
}

function Roster(
  props: TeamCardProps & {
    readonly onToggle: (id: string) => void;
    readonly onPick: (from: TradeTeamOut, player: TradePlayerOut) => void;
    /** Closes the roster; null while there is nothing to close it for. */
    readonly onDone: (() => void) | null;
    readonly takeFocus: boolean;
  },
): JSX.Element {
  const { team, gives, league, takeFocus } = props;
  const [query, setQuery] = useState("");
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (takeFocus) search.current?.focus({ preventScroll: true });
  }, []);
  const q = query.trim().toLowerCase();
  const players = (team?.players ?? []).filter((p) => q === "" || p.name.toLowerCase().includes(q));
  const full = gives.size >= league.maxPlayers;
  // With nobody chosen here the whole league is looked through; then only this team.
  const whole = props.onTake !== undefined && gives.size === 0;
  const others = whole ? elsewhere(league, [team?.teamId, props.exclude], q) : null;
  return (
    <div
      class="otl-roster"
      onKeyDown={(e) => {
        if (e.key === "Escape") props.onDone?.();
      }}
    >
      <div class="otl-roster-top">
        <input
          ref={search}
          type="search"
          aria-label={`Search players: ${props.title}`}
          placeholder="Search players"
          value={query}
          onInput={(e) => setQuery(e.currentTarget.value)}
        />
        {props.onDone !== null && (
          <button type="button" class="ot-btn" onClick={props.onDone}>
            Done
          </button>
        )}
      </div>
      <Found q={q} here={players.length} others={others?.length ?? null} />
      {players.length === 0 && (
        <NoneHere
          empty={team?.players.length === 0}
          chosen={props.onTake !== undefined && q !== "" ? chosenName(team, gives) : undefined}
          everywhere={others?.length === 0}
        />
      )}
      <p class="otl-fig-under">
        Under each face: expected points over the {plural(league.weeksCounted, "week")} counted.
      </p>
      <ul class="otl-trade-players">
        {players.map((p) => (
          <Tile
            key={p.playerId}
            player={p}
            reserve={team?.reserve?.includes(p.playerId) === true}
            chosen={gives.has(p.playerId)}
            full={full}
            onToggle={props.onToggle}
          />
        ))}
      </ul>
      {others !== null && (
        <Elsewhere
          faces={others}
          onPick={(from, player) => {
            setQuery("");
            search.current?.focus({ preventScroll: true });
            props.onPick(from, player);
          }}
        />
      )}
    </div>
  );
}

/** Who has to go before the league is looked through again. */
const chosenName = (team: TradeTeamOut | undefined, gives: ReadonlySet<string>) =>
  team?.players.find((p) => gives.has(p.playerId))?.name;

/** What the search found, for a screen reader: the faces change without a word. */
function Found(props: {
  readonly q: string;
  readonly here: number;
  /** null while only this team is looked through. */
  readonly others: number | null;
}): JSX.Element {
  const others = props.others === null ? "" : `, ${props.others} on other teams`;
  return (
    <p class="otl-sr" role="status">
      {props.q === "" ? "" : `${props.here} on this team${others}`}
    </p>
  );
}

/** No face of this team's to show; with someone chosen, how to look further. */
function NoneHere(props: {
  readonly empty: boolean;
  readonly chosen: string | undefined;
  /** The other teams were looked through too, and hold nobody by that name either. */
  readonly everywhere: boolean;
}): JSX.Element {
  const nobody = `Nobody by that name on ${props.everywhere ? "any other team" : "this team"}.`;
  return (
    <p class="otl-team-sub">
      {props.empty && !props.everywhere ? "This team has no players." : nobody}
      {props.chosen === undefined ? null : ` Remove ${props.chosen} to look through the league.`}
    </p>
  );
}

function Elsewhere(props: {
  readonly faces: NonNullable<ReturnType<typeof elsewhere>>;
  readonly onPick: (from: TradeTeamOut, player: TradePlayerOut) => void;
}): JSX.Element | null {
  if (props.faces.length === 0) return null;
  return (
    <>
      <h3 class="otl-others">On other teams</h3>
      <ul class="otl-trade-players">
        {props.faces.map(({ from, player: p }) => (
          <Tile
            key={`${from.teamId}:${p.playerId}`}
            player={p}
            reserve={from.reserve.includes(p.playerId)}
            team={from.label}
            chosen={false}
            full={false}
            onToggle={() => props.onPick(from, p)}
          />
        ))}
      </ul>
    </>
  );
}

/** How many faces from other teams a search shows. */
const OTHERS_SHOWN = 8;

/** The players of every team but `skip` whose name holds `q`, the most expected
 * points first; null with fewer than two letters, when nobody is looked for. */
function elsewhere(
  league: TradeLeagueOut,
  skip: readonly (string | null | undefined)[],
  q: string,
): { from: TradeTeamOut; player: TradePlayerOut }[] | null {
  if (q.length < 2) return null;
  return league.teams
    .filter((from) => !skip.includes(from.teamId))
    .flatMap((from) =>
      from.players
        .filter((p) => p.name.toLowerCase().includes(q))
        .map((player) => ({ from, player })),
    )
    .sort((a, b) => b.player.rosPoints - a.player.rosPoints)
    .slice(0, OTHERS_SHOWN);
}

/** A name under a face: a defense by its club ("Commanders"), and never broken inside a
 * word: one too long for the tile is set a step smaller. */
export function FaceName(props: {
  readonly player: { readonly name: string; readonly position: string | null };
}): JSX.Element {
  const { name, position } = props.player;
  const club =
    name
      .replace(/ D\/ST$/, "")
      .split(" ")
      .pop() ?? name;
  const shown = position === "DEF" ? club : name;
  const long = shown.split(/[ -]/).some((word) => word.length > 9);
  return <strong data-long={long ? "" : undefined}>{shown}</strong>;
}

/** One player of the roster: the whole tile is the checkbox. */
function Tile(props: {
  readonly player: TradePlayerOut;
  readonly reserve: boolean;
  readonly chosen: boolean;
  readonly full: boolean;
  readonly onToggle: (id: string) => void;
  /** His team, on a face from another one. */
  readonly team?: string;
}): JSX.Element {
  const { player: p, chosen } = props;
  return (
    <li>
      <label class="otl-tile-pick" data-chosen={chosen ? "" : undefined}>
        <input
          type="checkbox"
          checked={chosen}
          disabled={props.full && !chosen}
          onChange={() => props.onToggle(p.playerId)}
        />
        <Pic player={p} />
        <FaceName player={p} />{" "}
        <PlayerMeta
          short
          player={{ position: p.position, injury: status(p, props.reserve) }}
          notes={[p.unrated === true ? "not rated" : p.rosPoints.toFixed(0)]}
        />
        {props.team === undefined ? null : <small dir="auto"> {props.team}</small>}
      </label>
    </li>
  );
}

/** His injury status; a player in a reserve spot without one is on injured reserve. */
function status(p: TradePlayerOut, reserve: boolean): string | null {
  return p.injury ?? (reserve ? "IR" : null);
}

function FindButton(props: {
  readonly player: TradePlayerOut;
  readonly kind: "get" | "give";
  readonly active: boolean;
  readonly onFind: (player: NamedPlayer) => void;
}): JSX.Element {
  const { player, kind } = props;
  const text = kind === "get" ? "Find offers for him" : "Find a trade for him";
  return (
    <button
      type="button"
      class="otl-find-offers"
      aria-pressed={props.active}
      aria-label={`${text}: ${player.name}`}
      onClick={() => props.onFind({ kind, playerId: player.playerId, name: player.name })}
    >
      {text}
      <Icon name="chevron-right" />
    </button>
  );
}
