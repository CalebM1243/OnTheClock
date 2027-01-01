/**
 * "Go on with your draft": for someone who tried a draft without an account and signed in
 * (`?try=<pack>.<path>`, issue #1187). The picks stay the server's; this card only names
 * the four and asks. A draft never starts from the page's load.
 */
import type { JSX } from "preact";
import { keyHeaders } from "../core/ask";
import { useEffect, useState } from "preact/hooks";

import { useAccountProbe } from "../site/account-probe";
import { PlayerOpener, Tap, withNames } from "../player/Tap";
import { TURNS, ask, compareUrl, type Ending, type Place, type Seen } from "../try/data";
import { tryPlace } from "../try/link";
import {
  DEFAULT_SETTINGS,
  call,
  startPractice,
  type Answer,
  type Client,
  type PracticeFetch,
  type PracticeState,
} from "./load";

/** What the pack was made with: 12 teams, PPR, spot 6. */
const TRIED = { ...DEFAULT_SETTINGS, slot: 6 };

type Found = "asking" | "expired" | "failed" | readonly Seen[] | null;

/** Their four picks from the server's pack; null when the feature is off for them, "failed"
 * when the read did not arrive. */
async function fourPicks(api: Client, place: Place): Promise<Found> {
  const get = (url: string): ReturnType<PracticeFetch> =>
    api.fetch(`${api.baseUrl}${url}`, {
      headers: keyHeaders(api.baseUrl, api.token),
      credentials: "same-origin",
    });
  const fetchFn = async (url: string): Promise<Response> => {
    const answer = await get(url);
    return new Response(JSON.stringify(await answer.json()), { status: answer.status });
  };
  const ending = await ask<Ending>(fetchFn, compareUrl(place));
  if ("ok" in ending) return ending.ok.result.team.slice(0, TURNS);
  if (ending.error !== "gone") return "failed";
  const on = await ask<unknown>(fetchFn, "/api/v1/try");
  if ("ok" in on) return "expired";
  return on.error === "gone" ? null : "failed";
}

/** A player of the four: the try-out keeps no numbers beyond who he is. */
const tried = (p: Seen) => ({ ...p, team: p.nflTeam, facts: { tiles: [] } });

function names(picks: readonly Seen[]): string {
  const all = picks.map((p) => p.name);
  return `${all.slice(0, -1).join(", ")} and ${all.at(-1)}`;
}

export function FromTry(props: {
  readonly api: Client;
  readonly search: string;
  readonly onStarted: (draft: PracticeState) => void;
}): JSX.Element | null {
  const { api } = props;
  const [place] = useState(() => tryPlace(props.search));
  const probe = useAccountProbe();
  const signedIn = probe?.signedIn === true || api.token !== "";
  const [found, setFound] = useState<Found>("asking");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (place !== null && signedIn) void fourPicks(api, place).then(setFound);
  }, [signedIn, api.token, attempt]);
  if (place === null || !signedIn || found === "asking" || found === null) return null;
  if (found === "failed") {
    const again = (): void => {
      setFound("asking");
      setAttempt((n) => n + 1);
    };
    return (
      <section class="ots-card otp-from-try" aria-label="The draft you tried">
        <p role="alert">The draft you tried didn't load.</p>
        <button type="button" class="ot-btn" onClick={again}>
          Try again
        </button>
      </section>
    );
  }
  const start = async (go: () => Promise<Answer<PracticeState>>): Promise<void> => {
    setBusy(true);
    setProblem(null);
    const answer = await go();
    setBusy(false);
    if (answer.ok) props.onStarted(answer.value);
    else if (answer.status === 410) setFound("expired");
    else setProblem(answer.message);
  };
  const expired = found === "expired";
  return (
    <section class="ots-card otp-from-try" aria-label="The draft you tried">
      {expired ? (
        <p>That draft has expired. Start one with the same settings: 12 teams, PPR, spot 6.</p>
      ) : (
        <PlayerOpener platform="sleeper">
          <p>
            Go on with your draft: you have {withNames(names(found), found.map(tried))}. Round{" "}
            {TURNS + 1} is next.
          </p>
          <p>
            {found.map((p) => (
              <Tap key={p.pickNo} alone player={tried(p)} />
            ))}
          </p>
        </PlayerOpener>
      )}
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        disabled={busy}
        onClick={() =>
          void start(() =>
            expired ? startPractice(api, TRIED) : call(api, "/from-try", "POST", place),
          )
        }
      >
        {busy ? "Setting it up…" : expired ? "Start one" : "Go on with my draft"}
      </button>
      {problem === null ? null : <p role="alert">{problem}</p>}
    </section>
  );
}
