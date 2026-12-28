/** "Fill in from my league": the team names of the person's own league. Draft order and
 * Host a draft both offer it. Nothing shows signed out or with no Sleeper or ESPN league. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { useAccountProbe } from "./account-probe";
import { loadNames, type OwnLeague } from "./league-names";
import { loadSetupWithLeague } from "./league-link";

export interface Door {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly storage: TextStore;
}

export function FillFromLeague(
  props: Door & {
    readonly onNames: (names: readonly string[], league: OwnLeague) => void;
    /** The class of the line that says what went wrong. */
    readonly problemClass?: string;
  },
): JSX.Element | null {
  const probe = useAccountProbe();
  const token = loadRemembered(props.storage).token;
  const { source } = loadSetupWithLeague(props.storage);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const signedIn = token !== "" || probe?.signedIn === true;
  if (!signedIn || (source.kind !== "sleeper" && source.kind !== "espn")) return null;
  const league: OwnLeague = { kind: source.kind, id: source.id };
  const fill = (): void => {
    setBusy(true);
    setProblem("");
    void loadNames(props.fetch, props.serverUrl, token, league).then((got) => {
      setBusy(false);
      if (got.kind === "ok") props.onNames(got.names, league);
      else
        setProblem(got.kind === "needs-key" ? "Sign in again, then try once more." : got.message);
    });
  };
  return (
    <>
      <button type="button" class="ot-btn" aria-busy={busy} disabled={busy} onClick={fill}>
        {busy ? "Reading your league…" : "Fill in from my league"}
      </button>
      {problem !== "" && (
        <p class={props.problemClass} role="alert">
          {problem}
        </p>
      )}
    </>
  );
}
