/** Under his facts in a draft, asked for only once the view is open (#3150): "Since last
 * season" and what is in the news. Slow or failed, nothing is said. */
import type { FunctionComponent, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { bareId } from "../core/player-id";
import { checkServerUrl } from "../core/server-url";
import type { LeagueFetch } from "../league/load";
import { browserStore } from "../site/browser-store";
import type { PastPlace } from "./EarlierSeasons";
import { offSeason } from "./since-season";

/** How the draft page asks the server. */
export interface AskFrom {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch?: unknown;
}

function placeOf(from: AskFrom): PastPlace | null {
  const checked = checkServerUrl(from.serverUrl);
  if (!checked.ok) return null;
  const get = (from.fetch ?? fetch) as LeagueFetch;
  // Same origin only: a signed-in page's cookie goes with it, nowhere else.
  const ask: LeagueFetch = (url, init) => get(url, { ...init, credentials: "same-origin" });
  return {
    fetch: ask,
    serverUrl: checked.url,
    token: from.token,
    platform: "sleeper",
    storage: browserStore(),
    leagueId: "",
  };
}

interface Part {
  readonly at: PastPlace;
  readonly playerId: string;
}

function useParts() {
  const [parts, setParts] = useState<{
    Since?: FunctionComponent<Part>;
    News?: FunctionComponent<Part>;
  }>({});
  useEffect(() => {
    // Each adds to the view: without it, the rest is all there.
    const none = (): void => undefined;
    void import("./SinceLast").then((m) => setParts((p) => ({ ...p, Since: m.SinceLast })), none);
    void import("./InTheNews").then((m) => setParts((p) => ({ ...p, News: m.InTheNews })), none);
  }, []);
  return parts;
}

export function DraftLater(props: {
  readonly from: AskFrom;
  readonly playerId: string;
  readonly position: string | null;
}): JSX.Element | null {
  const { Since, News } = useParts();
  const [at] = useState(() => placeOf(props.from));
  // A defense has nothing of either kind.
  if (at === null || props.position === "DEF") return null;
  const playerId = bareId(props.playerId);
  return (
    <>
      {Since && offSeason(new Date()) && <Since key={`s${playerId}`} at={at} playerId={playerId} />}
      {News && <News key={`n${playerId}`} at={at} playerId={playerId} />}
    </>
  );
}
