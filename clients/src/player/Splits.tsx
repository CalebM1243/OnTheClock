/** The "With and without" fold of the player view, under how he is used (issue #2876): its
 * script and numbers come when it is opened. Kickers and defenses have none. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayerView } from "../core/api.gen";
import type { SplitsPlace } from "../with-without/load";

const POSITIONS = new Set(["QB", "RB", "WR", "TE"]);

export function Splits(props: {
  readonly at: Partial<Omit<SplitsPlace, "platform">> & {
    readonly platform: SplitsPlace["platform"];
    readonly player: { readonly position: string | null };
  };
  /** The player view's answer. */
  readonly view: PlayerView;
}): JSX.Element | null {
  const [Part, setPart] = useState<(typeof import("./WithWithout"))["WithWithout"] | null>(null);
  const { fetch, serverUrl, storage, token, platform, leagueId, player } = props.at;
  const { view } = props;
  const position = view.ahead?.player.position ?? player.position;
  // Only one who has played this season.
  if (view.season === null || !POSITIONS.has(position ?? "") || platform === "yahoo") return null;
  if (fetch === undefined || serverUrl === undefined || storage === undefined) return null;
  if (token === undefined || leagueId === undefined) return null;
  const at = { fetch, serverUrl, storage, token, platform, leagueId };
  const open = (event: Event): void => {
    if (Part !== null || !(event.currentTarget as HTMLDetailsElement).open) return;
    import("./WithWithout").then(
      (module) => setPart(() => module.WithWithout),
      () => undefined,
    );
  };
  return (
    <details class="otv-past-box" onToggle={open}>
      <summary>With and without</summary>
      {Part !== null && <Part key={view.playerId} at={at} playerId={view.playerId} />}
    </details>
  );
}
