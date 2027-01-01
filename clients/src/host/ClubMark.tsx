/** A club's logo in a board cell that has the room for it (the style sheet decides); one
 * that doesn't load leaves nothing. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { logoUrl } from "../ui/PlayerPic";

export function ClubMark({ team }: { readonly team: string | null }): JSX.Element | null {
  // Washington is WSH on the logo server.
  const src = logoUrl(team === "WAS" ? "WSH" : team);
  const [failed, setFailed] = useState("");
  if (src === "" || failed === src) return null;
  return (
    <span class="oth-club" aria-hidden="true">
      <img
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => setFailed(src)}
        src={src}
      />
    </span>
  );
}
