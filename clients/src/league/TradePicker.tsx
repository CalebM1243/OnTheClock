/**
 * One side of a trade on "Check a trade": a card with the team, the players chosen (picture,
 * name, number, a remove button) and "Add a player", which opens the team's roster as a wall
 * of faces with a search field and closes again after Done. While nothing is chosen, a side
 * may show its roster from the start. Choosing and removing only change the picks.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { PlayerMeta } from "../ui/PlayerMeta";
import { Pic } from "./pics";
import { plural } from "./plural";
import type { NamedPlayer } from "./trade-load";
import { teamNumber } from "./TradePieces";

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
  /** Said under "Add a player" while this side has nobody. */
  readonly hint?: string | undefined;
  readonly league: TradeLeagueOut;
  readonly team: TradeTeamOut | undefined;
  readonly exclude: string | null;
  readonly gives: ReadonlySet<string>;
  readonly onTeam: (id: string) => void;
  readonly onGives: (next: ReadonlySet<string>) => void;
  /** Ask for offers for one player; null while ideas aren't shown. */
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly named: NamedPlayer | null;
}

export function TeamCard(props: TeamCardProps): JSX.Element {
  const { team, gives, league } = props;
  const { fromStart, nothing, filled } = props;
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
    if (closed.current && wall === null) add.current?.focus();
    closed.current = false;
  }, [wall]);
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
      {wall !== null ? (
        <Roster {...props} onToggle={toggle} onDone={done} takeFocus={wall === "tapped"} />
      ) : (
        <>
          <Chosen {...props} players={chosen} onRemove={toggle} />
          <button
            ref={add}
            type="button"
            class={chosen.length === 0 ? "otl-add otl-add-first" : "otl-add"}
            aria-label={`Add a player: ${props.title}`}
            aria-describedby={hint !== null ? `${id}-hint` : undefined}
            onClick={() => setWall("tapped")}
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
    </section>
  );
}

/** Whose side it is: the team's disc, what it does in the trade, and its name as a list to
 * pick another team from. */
function TeamHead(props: TeamCardProps & { readonly id: string }): JSX.Element {
  const { team, league } = props;
  const tendency = team === undefined || team.mine ? null : (team.tendency ?? null);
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
              .filter((t) => t.teamId !== props.exclude)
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
  return `${team.label}${team.mine ? " (you)" : ""} · ${team.record}`;
}

function Chosen(
  props: TeamCardProps & {
    readonly players: readonly TradePlayerOut[];
    readonly onRemove: (id: string) => void;
  },
): JSX.Element | null {
  const { team, onFind } = props;
  if (props.players.length === 0) return null;
  return (
    <ul class="otl-chosen">
      {props.players.map((p) => (
        <li key={p.playerId}>
          <Pic player={p} />
          <span class="otl-tface-words">
            <strong>{p.name}</strong>{" "}
            <PlayerMeta
              player={{ ...p, injury: status(p, team?.reserve?.includes(p.playerId) === true) }}
            />
          </span>
          <span class="otl-fig">
            <span class="otl-fig-num">{p.rosPoints.toFixed(0)}</span>{" "}
            <span class="otl-fig-under">pts</span>
          </span>
          <button
            type="button"
            class="otl-remove"
            aria-label={`Remove ${p.name}`}
            onClick={() => props.onRemove(p.playerId)}
          >
            <Icon name="x" />
          </button>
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

function Roster(
  props: TeamCardProps & {
    readonly onToggle: (id: string) => void;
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
      {players.length === 0 && <p class="otl-team-sub">Nobody by that name on this team.</p>}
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
    </div>
  );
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
          notes={[p.rosPoints.toFixed(0)]}
        />
      </label>
    </li>
  );
}

/** His injury status; a player in a reserve spot without one is on injured reserve. */
function status(p: TradePlayerOut, reserve: boolean): string | null {
  return p.injury ?? (reserve ? "IR" : null);
}

const FINDABLE = new Set(["QB", "RB", "WR", "TE"]);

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
