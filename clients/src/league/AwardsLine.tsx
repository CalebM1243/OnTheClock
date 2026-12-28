/** The Season recap's line to the awards shelf (issue #2277): "7 weekly awards". Nothing
 * while it is read, when it can't be, or when your team won none. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadAwards } from "./awards-load";
import type { LeagueFetch, Platform } from "./load";
import { plural } from "./plural";

export function AwardsLine(props: {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username?: string | undefined;
}): JSX.Element | null {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [total, setTotal] = useState(0);
  useEffect(() => {
    let live = true;
    setTotal(0);
    void loadAwards(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (!live || result.kind !== "ok") return;
      const { teams, mine } = result.awards;
      setTotal(teams.find((t) => t.team === mine)?.total ?? 0);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username]);
  if (total === 0) return null;
  return (
    <p class="otl-note">
      <a href="#awards" style={{ display: "inline-flex", alignItems: "center", minHeight: "44px" }}>
        {plural(total, "weekly award")}
      </a>{" "}
      on your shelf.
    </p>
  );
}
