/** A club's logo on its color, or its letters when there is no picture. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { logoUrl } from "../ui/PlayerPic";
import { teamColor } from "../ui/team-colors";

/** The logo server's name for a club where it differs from ours. */
const LOGO: Readonly<Record<string, string>> = { WAS: "WSH" };

export function ClubLogo(props: { readonly code: string }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const src = logoUrl(LOGO[props.code] ?? props.code);
  const color = teamColor(props.code);
  const picture = src !== "" && !failed;
  return (
    <span
      class={picture ? "ont-logo" : "ont-logo ont-logo-letters"}
      style={{ "--team": color.fill, "--team-ink": color.ink }}
      aria-hidden="true"
    >
      {picture ? (
        <img
          alt=""
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
          src={src}
        />
      ) : (
        <span data-letters={props.code} />
      )}
    </span>
  );
}
