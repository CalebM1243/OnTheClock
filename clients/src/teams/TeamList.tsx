/** Every club, by division: one tap to its page. With a league chosen, the clubs of your
 * players stand first (issue #3079). */
import type { JSX } from "preact";

import type { Mine } from "../schedule/mine";
import { PlayerPic, type PicSource } from "../ui/PlayerPic";
import { CLUBS, DIVISION_NAMES, teamHref, type Club } from "./clubs";
import { ClubLogo } from "./ClubLogo";

/** Your players by club; "reading" holds the group's room while the league is read. */
export type Yours = { readonly by: Mine; readonly source: PicSource } | "reading" | null;

/** How many faces a club shows before "+2". */
const FACES = 2;
/** Room for this many clubs is held while the rosters are read: a usual roster's worth. */
const HELD = 12;

/** Your men at one club, best first: the rosters don't say who starts. */
function Faces(props: {
  readonly club: Club;
  readonly yours: Exclude<Yours, "reading" | null>;
}): JSX.Element {
  const { by, source } = props.yours;
  const men = [...(by.get(props.club.code) ?? [])].sort((a, b) => b.rosPoints - a.rosPoints);
  return (
    <span class="ont-faces">
      <span class="ot-sr">Your players: {men.map((p) => p.name).join(", ")}</span>
      {men.slice(0, FACES).map((player) => (
        <PlayerPic key={player.playerId} player={player} source={source} size="s" />
      ))}
      {men.length > FACES && <span aria-hidden="true">+{men.length - FACES}</span>}
    </span>
  );
}

function ClubItem(props: {
  readonly club: Club;
  readonly line: string | undefined;
  readonly yours?: Exclude<Yours, "reading" | null>;
}): JSX.Element {
  const { club } = props;
  return (
    <li>
      <a class="ont-club" href={teamHref(club.code)}>
        <ClubLogo code={club.code} />
        <span>
          <small class="ont-city">{club.city}</small> {club.name}
          <span class="ont-line">
            {/* Held empty until the schedule says, so that nothing jumps. */}
            <small class="ont-week">{props.line ?? "\u00a0"}</small>
            {props.yours !== undefined && <Faces club={club} yours={props.yours} />}
          </span>
        </span>
      </a>
    </li>
  );
}

function Group(props: {
  readonly title: string;
  readonly class?: string;
  readonly children: JSX.Element[];
}): JSX.Element {
  return (
    <section class={`ots-card ont-division ${props.class ?? ""}`} aria-label={props.title}>
      <h2>{props.title}</h2>
      <ul>{props.children}</ul>
    </section>
  );
}

const YOUR_CLUBS = "Your players' clubs";

function YourClubs(props: {
  readonly clubs: readonly Club[];
  readonly lines: ReadonlyMap<string, string>;
  readonly yours: Yours;
}): JSX.Element | null {
  const { yours, lines } = props;
  if (yours === null) return null;
  if (yours === "reading")
    return (
      <Group title={YOUR_CLUBS} class="ont-yours">
        {Array.from({ length: HELD }, (_, i) => (
          <li key={i} class="ont-held" aria-hidden="true" />
        ))}
      </Group>
    );
  const held = props.clubs.filter((club) => yours.by.has(club.code));
  if (held.length === 0) return null;
  return (
    <Group title={YOUR_CLUBS} class="ont-yours">
      {held.map((club) => (
        <ClubItem key={club.code} club={club} line={lines.get(club.code)} yours={yours} />
      ))}
    </Group>
  );
}

const NO_LINES: ReadonlyMap<string, string> = new Map();

/** `only`: the clubs to show (`null` or left out: all). */
export function TeamList(props: {
  readonly only?: ReadonlySet<string> | null;
  /** This week's line by club ("at MIA"). */
  readonly lines?: ReadonlyMap<string, string>;
  readonly yours?: Yours;
}): JSX.Element {
  const only = props.only ?? null;
  const lines = props.lines ?? NO_LINES;
  const yours = props.yours ?? null;
  const clubs = only === null ? CLUBS : CLUBS.filter((club) => only.has(club.code));
  const mine = yours === null || yours === "reading" ? null : yours.by;
  const rest = clubs.filter((club) => mine === null || !mine.has(club.code));
  const divisions = DIVISION_NAMES.filter((d) => rest.some((club) => club.division === d));
  return (
    <div class="ont-divisions">
      <YourClubs clubs={clubs} lines={lines} yours={yours} />
      {divisions.map((division) => (
        <Group key={division} title={division}>
          {rest
            .filter((club) => club.division === division)
            .map((club) => (
              <ClubItem key={club.code} club={club} line={lines.get(club.code)} />
            ))}
        </Group>
      ))}
    </div>
  );
}
