/** Every team's lineup so far: its starting spots, the empty ones named, and the bench in
 * one line. The host's "Teams" view, and the TV's screen once the draft is over. */
import type { JSX } from "preact";

import { type Seat, shortName, teamList } from "./exports";
import { type Draft, onClock, ownerOf, type Spot } from "./model";

const SPOT_WORDS: Partial<Record<Spot, string>> = { FLEX: "Flex", DEF: "DEF" };
const spotWord = (spot: Spot): string => SPOT_WORDS[spot] ?? spot;

const named = (seat: Seat): string =>
  seat.entry === null ? "" : shortName(seat.entry.player.name, seat.entry.player.position);

/** "A. Back, B. Wide, 2 open"; "" with no bench. */
export function benchLine(seats: readonly Seat[]): string {
  const bench = seats.filter((seat) => seat.spot === "BN");
  const open = bench.filter((seat) => seat.entry === null).length;
  return [...bench.map(named), open > 0 ? `${open} open` : ""].filter(Boolean).join(", ");
}

function Team(props: {
  readonly draft: Draft;
  readonly team: number;
  readonly now: boolean;
}): JSX.Element {
  const seats = teamList(props.draft, props.team);
  const bench = benchLine(seats);
  return (
    <section class="oth-team" data-now={props.now ? "" : undefined}>
      <h2>{props.draft.setup.teams[props.team]}</h2>
      <ul>
        {seats
          .filter((seat) => seat.spot !== "BN")
          .map((seat, at) => (
            <li key={at} data-empty={seat.entry === null ? "" : undefined}>
              <b>{spotWord(seat.spot)}</b>{" "}
              <span>{seat.entry === null ? "Empty" : named(seat)}</span>
            </li>
          ))}
      </ul>
      {bench !== "" && (
        <p class="oth-bench">
          <b>Bench</b> {bench}
        </p>
      )}
    </section>
  );
}

export function Teams({ draft }: { readonly draft: Draft }): JSX.Element {
  const up = onClock(draft);
  const clock = up === null ? null : ownerOf(draft, up);
  // Two rows of teams on a wide screen.
  const columns = Math.ceil(draft.setup.teams.length / 2);
  return (
    <div class="oth-teams" style={{ "--cols": String(columns) }}>
      {draft.setup.teams.map((_, team) => (
        <Team key={team} draft={draft} team={team} now={team === clock} />
      ))}
    </div>
  );
}
