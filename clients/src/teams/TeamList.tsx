/** Every club, by division: one tap to its page. */
import type { JSX } from "preact";

import { CLUBS, DIVISION_NAMES, teamHref } from "./clubs";
import { ClubLogo } from "./ClubLogo";

export function TeamList(): JSX.Element {
  return (
    <div class="ont-divisions">
      {DIVISION_NAMES.map((division) => (
        <section key={division} class="ots-card ont-division" aria-label={division}>
          <h2>{division}</h2>
          <ul>
            {CLUBS.filter((club) => club.division === division).map((club) => (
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
