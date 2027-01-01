/** The team that won: a few letters or its number, then Enter. A tap works too. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import { type Auction, mostBid, openSpots, teamName } from "./auction-model";
import { plain } from "./players";

/** The teams a few typed letters or a number name; every team for nothing typed. */
export function teamsFor(teams: readonly string[], typed: string): number[] {
  const all = teams.map((_, team) => team);
  const query = plain(typed);
  if (query === "") return all;
  const numbered = all.filter((team) => String(team + 1) === query);
  if (numbered.length > 0) return numbered;
  return all.filter((team) => plain(teams[team] ?? "").includes(query));
}

export function TeamPick(props: {
  readonly auction: Auction;
  readonly onTeam: (team: number) => void;
}): JSX.Element {
  const { auction } = props;
  const [typed, setTyped] = useState("");
  const [moved, setMoved] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => input.current?.focus(), []);
  const found = teamsFor(auction.setup.teams, typed).filter((team) => openSpots(auction, team) > 0);
  const at = Math.min(moved, found.length - 1);
  const key = (event: KeyboardEvent): void => {
    if (event.key === "ArrowDown") setMoved(Math.min(found.length - 1, at + 1));
    else if (event.key === "ArrowUp") setMoved(Math.max(0, at - 1));
    else if (event.key === "Enter") {
      const team = found[at];
      if (team !== undefined) props.onTeam(team);
    } else return;
    event.preventDefault();
  };
  return (
    <div class="oth-search">
      <label>
        <span>Team that won</span>
        <input
          ref={input}
          type="search"
          value={typed}
          autoComplete="off"
          enterKeyHint="next"
          onKeyDown={key}
          onInput={(event) => {
            setTyped(event.currentTarget.value);
            setMoved(0);
          }}
        />
      </label>
      <ul class="oth-winners">
        {found.map((team, place) => (
          <li key={team}>
            <button
              type="button"
              data-at={place === at ? "" : undefined}
              onClick={() => props.onTeam(team)}
            >
              <b>{teamName(auction, team)}</b> <span>max ${mostBid(auction, team)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
