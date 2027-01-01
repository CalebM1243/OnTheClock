/** One table: a division, or a whole conference. A real table that scrolls sideways on a
 * phone with the club's column staying put. */
import type { JSX } from "preact";
import { ClubLink } from "../site/ClubLink";
import { useState } from "preact/hooks";

import type { ClubStandingOut } from "../core/api.gen";
import { logoUrl } from "../ui/PlayerPic";
import { clubName, nextWords, percentWords, recordWords, runWords } from "./words";

const COLUMNS: readonly {
  readonly head: string;
  readonly said?: string;
  /** Left off a phone until "All columns" is pressed. */
  readonly more?: boolean;
  readonly cell: (club: ClubStandingOut) => string;
}[] = [
  { head: "W-L", said: "Won and lost", cell: (c) => recordWords(c.record) },
  { head: "Pct", said: "Win percent", cell: (c) => percentWords(c.record.percent) },
  { head: "Div", said: "Division record", cell: (c) => recordWords(c.inDivision) },
  { head: "PF", more: true, said: "Points for", cell: (c) => String(c.pointsFor) },
  { head: "PA", more: true, said: "Points against", cell: (c) => String(c.pointsAgainst) },
  { head: "Conf", more: true, said: "Conference record", cell: (c) => recordWords(c.inConference) },
  { head: "Home", more: true, cell: (c) => recordWords(c.home) },
  { head: "Away", more: true, cell: (c) => recordWords(c.away) },
  { head: "Last 5", more: true, cell: (c) => c.last.join(" ") },
  { head: "Run", more: true, cell: (c) => runWords(c.run) },
];

/** The club's logo; nothing where there is none. */
function Logo({ team }: { readonly team: string }): JSX.Element | null {
  const [failed, setFailed] = useState(false);
  const src = logoUrl(team);
  if (failed || src === "") return null;
  return (
    <img
      alt=""
      width={24}
      height={24}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      src={src}
    />
  );
}

function Row(props: {
  readonly club: ClubStandingOut;
  readonly place: number;
  readonly level: boolean;
  readonly mine: boolean;
}): JSX.Element {
  const { club } = props;
  const next = nextWords(club);
  return (
    <tr>
      <th scope="row">
        <span class="onf-club">
          <span class="onf-place">{props.place}</span>
          <Logo team={club.team} />
          <span class="onf-who">
            <ClubLink code={club.team}>{clubName(club.team)}</ClubLink>
            {props.mine && (
              <span class="onf-mine">
                <span class="ot-sr">, you have players here</span>
              </span>
            )}
            {props.level && <small> level</small>}
            {next !== "" && <small class="onf-next">{next}</small>}
          </span>
        </span>
      </th>
      {COLUMNS.map((column) => (
        <td key={column.head} class={column.more ? "onf-extra" : undefined}>
          {column.cell(club)}
        </td>
      ))}
    </tr>
  );
}

export function Table(props: {
  readonly title: string;
  readonly clubs: readonly ClubStandingOut[];
  /** Which of the two places to show. */
  readonly by: "division" | "conference";
  readonly mine: ReadonlySet<string>;
}): JSX.Element {
  const division = props.by === "division";
  return (
    <div class="onf-scroll" role="region" aria-label={props.title} tabIndex={0}>
      <table class="onf-table">
        <caption>{props.title}</caption>
        <thead>
          <tr>
            <th scope="col">Club</th>
            {COLUMNS.map((column) => (
              <th key={column.head} scope="col" class={column.more ? "onf-extra" : undefined}>
                {column.said === undefined ? (
                  column.head
                ) : (
                  <>
                    <span aria-hidden="true">{column.head}</span>
                    <span class="ot-sr">{column.said}</span>
                  </>
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.clubs.map((club) => (
            <Row
              key={club.team}
              club={club}
              place={division ? club.place : club.conferencePlace}
              level={division ? club.level : club.conferenceLevel}
              mine={props.mine.has(club.team)}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}
