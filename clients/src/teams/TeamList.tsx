/** Every club, by division: one tap to its page. */
import type { JSX } from "preact";

import { CLUBS, DIVISION_NAMES, teamHref } from "./clubs";
import { ClubLogo } from "./ClubLogo";

/** `only`: the clubs to show (`null` or left out: all). */
export function TeamList(props: { readonly only?: ReadonlySet<string> | null }): JSX.Element {
  const only = props.only ?? null;
  const clubs = only === null ? CLUBS : CLUBS.filter((club) => only.has(club.code));
  const divisions = DIVISION_NAMES.filter((d) => clubs.some((club) => club.division === d));
  return (
    <div class="ont-divisions">
      {divisions.map((division) => (
        <section key={division} class="ots-card ont-division" aria-label={division}>
          <h2>{division}</h2>
          <ul>
            {clubs
              .filter((club) => club.division === division)
              .map((club) => (
                <li key={club.code}>
                  <a class="ont-club" href={teamHref(club.code)}>
                    <ClubLogo code={club.code} />
                    <span>
                      <small>{club.city}</small>
                      {club.name}
                    </span>
                  </a>
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
