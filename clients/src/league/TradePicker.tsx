/**
 * One side of a trade on "Check a trade": a card with the players chosen (picture, name,
 * number, a remove button) and "Add a player", which opens the team's roster as a list with
 * a search field and closes again after Done. Choosing and removing only change the picks.
 */
import { TeamDisc } from "../site/TeamDisc";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { Pic } from "./pics";
import { plural } from "./plural";
import type { NamedPlayer } from "./trade-load";

export interface TeamCardProps {
  readonly title: string;
  readonly league: TradeLeagueOut;
  readonly team: TradeTeamOut | undefined;
  /** The heading a jump to this view lands on. */
  readonly lands?: boolean;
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
  const [open, setOpen] = useState(false);
  const add = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) add.current?.focus();
    wasOpen.current = open;
  }, [open]);
  const toggle = (id: string): void => {
    const next = new Set(gives);
    if (next.has(id)) next.delete(id);
    else if (next.size < league.maxPlayers) next.add(id);
    props.onGives(next);
  };
  const chosen = (team?.players ?? []).filter((p) => gives.has(p.playerId));
  const id = `otl-side-${props.title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section class="ots-card otl-trade-team" aria-labelledby={id}>
      <div class="otl-team-head">
        <h2 id={id} tabIndex={-1} {...(props.lands === true ? { "data-page-heading": "" } : {})}>
          {props.title}
        </h2>
        {team !== undefined && (
          <TeamDisc team={Number(team.teamId)} name={team.label} mine={team.mine} />
        )}
        <label class="otl-pick">
          Team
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
      </div>
      {team?.tendency !== undefined && team.tendency !== null && (
        <p class="otl-note otl-tend">{team.tendency}</p>
      )}
      <Chosen players={chosen} reserve={team?.reserve ?? []} onRemove={toggle} />
      {open ? (
        <Roster {...props} onToggle={toggle} onDone={() => setOpen(false)} />
      ) : (
        <button
          ref={add}
          type="button"
          class="otl-small otl-add"
          aria-label={`Add a player: ${props.title}`}
          onClick={() => setOpen(true)}
        >
          Add a player
        </button>
      )}
    </section>
  );
}

export function teamName(team: TradeTeamOut): string {
  return `${team.label}${team.mine ? " (you)" : ""} · ${team.record}`;
}

function meta(p: TradePlayerOut, reserve: readonly string[]): string {
  const parts = [p.position, p.team].filter(Boolean).join(" · ");
  return reserve.includes(p.playerId) ? `${parts} · IR` : parts;
}

function Who(props: { readonly p: TradePlayerOut; readonly reserve: readonly string[] }) {
  const { p } = props;
  return (
    <span class="otl-trade-name">
      {p.name}
      <span class="otl-trade-meta">{meta(p, props.reserve)}</span>
      {p.injury !== null && <span class="otl-hurt"> {p.injury}</span>}
    </span>
  );
}

function Chosen(props: {
  readonly players: readonly TradePlayerOut[];
  readonly reserve: readonly string[];
  readonly onRemove: (id: string) => void;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <ul class="otl-chosen">
      {props.players.map((p) => (
        <li key={p.playerId}>
          <Pic player={p} />
          <Who p={p} reserve={props.reserve} />
          <span class="otl-trade-pts">{p.rosPoints.toFixed(0)}</span>
          <button
            type="button"
            class="otl-small otl-remove"
            aria-label={`Remove ${p.name}`}
            onClick={() => props.onRemove(p.playerId)}
          >
            <Icon name="x" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function Roster(
  props: TeamCardProps & {
    readonly onToggle: (id: string) => void;
    readonly onDone: () => void;
  },
): JSX.Element {
  const { team, gives, league } = props;
  const [query, setQuery] = useState("");
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => search.current?.focus({ preventScroll: true }), []);
  const q = query.trim().toLowerCase();
  const players = (team?.players ?? []).filter((p) => q === "" || p.name.toLowerCase().includes(q));
  return (
    <div
      class="otl-roster"
      onKeyDown={(e) => {
        if (e.key === "Escape") props.onDone();
      }}
    >
      <input
        ref={search}
        type="search"
        aria-label={`Search players: ${props.title}`}
        placeholder="Search players"
        value={query}
        onInput={(e) => setQuery(e.currentTarget.value)}
      />
      <ul class="otl-trade-players">
        {players.map((p) => (
          <li key={p.playerId} class={gives.has(p.playerId) ? "otl-ticked" : undefined}>
            <label>
              <input
                type="checkbox"
                checked={gives.has(p.playerId)}
                onChange={() => props.onToggle(p.playerId)}
              />
              <Who p={p} reserve={team?.reserve ?? []} />
              <span class="otl-trade-pts">{p.rosPoints.toFixed(0)}</span>
            </label>
            {props.onFind !== null && FINDABLE.has(p.position ?? "") && team !== undefined && (
              <FindButton
                player={p}
                kind={team.mine ? "give" : "get"}
                active={props.named?.playerId === p.playerId}
                onFind={props.onFind}
              />
            )}
          </li>
        ))}
      </ul>
      <p class="otl-note">
        Numbers: expected points over the {plural(league.weeksCounted, "week")} counted.
      </p>
      <button type="button" class="otl-small otl-done" onClick={props.onDone}>
        Done
      </button>
    </div>
  );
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
    </button>
  );
}
