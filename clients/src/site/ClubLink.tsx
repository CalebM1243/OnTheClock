/** An NFL club's name or logo as a way to the club's page (#2271). Only for pages that are
 * signed in: the club pages need it. */
import type { ComponentChildren, JSX } from "preact";
import { useContext } from "preact/hooks";

import { OnlyPages } from "../league/limit";
import { clubOf } from "../teams/clubs";

/** A finger's width to touch, whatever is drawn inside. */
export const CLUB_LINK_CSS = `
.ot-club { display: inline-flex; align-items: center; justify-content: center; min-width: 44px; min-height: 44px; }
`;

/** `children` as they are for a code that is no club's, and in the sample league. */
export function ClubLink(props: {
  readonly code: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  const sample = useContext(OnlyPages) !== null;
  const club = clubOf(props.code);
  if (club === null || sample) return <>{props.children}</>;
  return (
    <a
      class="ot-club"
      href={`/app/teams/#team/${club.code}`}
      aria-label={`${props.code}, ${club.city} ${club.name}`}
    >
      {props.children}
    </a>
  );
}
