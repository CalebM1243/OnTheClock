/** A link to the page on ESPN or Sleeper where the change is made. The page never makes
 * a change itself; this only saves finding the league and the team. */
import type { JSX } from "preact";
import type { Platform } from "./load";
import { platformLink, siteName } from "./platform-link";

export interface Go {
  readonly platform: Platform;
  readonly leagueId: string;
}

export function GoLink(props: {
  readonly go: Go | undefined;
  readonly what: "lineup" | "move";
}): JSX.Element | null {
  if (props.go === undefined) return null;
  const href = platformLink(props.go.platform, props.go.leagueId);
  if (href === null) return null;
  const verb = props.what === "lineup" ? "Change it on" : "Make the move on";
  return (
    <p class="otl-go">
      <a class="ot-btn" data-kind="primary" href={href} target="_blank" rel="noopener noreferrer">
        {verb} {siteName(props.go.platform)}
      </a>
    </p>
  );
}
