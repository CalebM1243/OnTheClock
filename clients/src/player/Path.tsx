/**
 * "In your league" (issue #2308): how he was drafted, claimed, dropped and traded in this
 * league, and what he did for each team. The server is asked only when the fold is opened.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { PathStay, PathStep, PlayerPathOut } from "../core/api.gen";
import { chosenLeague, failure, request, type Platform } from "../league/load";
import { Problem } from "../site/Problem";
import { asking, type PlayerPlace } from "./load";

type Loaded =
  | { readonly kind: "ok"; readonly path: PlayerPathOut }
  | { readonly kind: "none"; readonly message: string }
  | { readonly kind: "problem"; readonly message: string };

const NO_HISTORY = "His moves show once your league's history has been read.";
const NEVER = "He hasn't been on a team in this league this season.";

interface PathProps {
  readonly place: PlayerPlace;
  readonly leagueId: string;
  readonly playerId: string;
}

async function loadPath(props: PathProps): Promise<Loaded> {
  const { place, leagueId, playerId } = props;
  const user =
    place.platform === "sleeper" ? (chosenLeague(place.storage, "sleeper")?.username ?? "") : "";
  const path =
    `/api/v1/${place.platform}/leagues/${encodeURIComponent(leagueId)}` +
    `/players/${encodeURIComponent(playerId)}/path${asking(place.platform, user)}`;
  const got = await request<Loaded>(
    place.fetch,
    place.serverUrl,
    place.token,
    path,
    async (answer, sent) => {
      if (answer.status === 404 || answer.status === 409) {
        return { kind: "none", message: NO_HISTORY };
      }
      if (answer.status !== 200) return failure(answer.status, sent, NO_HISTORY);
      const body = (await answer.json()) as Partial<PlayerPathOut> | null;
      return Array.isArray(body?.steps) && Array.isArray(body.stays)
        ? { kind: "ok", path: body as PlayerPathOut }
        : { kind: "none", message: NO_HISTORY };
    },
    20_000,
  );
  if (got.kind === "needs-key") return { kind: "problem", message: "Sign in to see this." };
  return got.kind === "stale" ? { kind: "none", message: got.message } : got;
}

type Named = (team: number) => string;

function cost(step: PathStep): string {
  if (step.price !== null) return ` for $${step.price}`;
  return step.round === null ? "" : ` in round ${step.round} (pick ${step.pick})`;
}

/** One move in a sentence: "Traded from Team A to you, week 5." */
export function stepWords(step: PathStep, named: Named): string {
  const who = named(step.team);
  const week = `week ${step.week}`;
  switch (step.kind) {
    case "drafted":
      return `Drafted by ${who}${cost(step)}.`;
    case "kept":
      return `Kept by ${who}${cost(step)}.`;
    case "traded":
      return `Traded${step.other === null ? "" : ` from ${named(step.other)}`} to ${who}, ${week}.`;
    case "dropped":
      return `Dropped by ${who}, ${week}.`;
    case "joined":
      return `Joined ${who}, ${week}.`;
    default:
      return `Picked up by ${who}${cost(step)}, ${week}.`;
  }
}

/** "Yours, weeks 10 to 16: started 6, 71.4 points; 18.2 on your bench." */
export function stayWords(stay: PathStay, named: Named, mine: number | null): string {
  const yours = stay.team === mine;
  const who = yours ? "Yours" : named(stay.team);
  const weeks =
    stay.first === stay.last ? `week ${stay.first}` : `weeks ${stay.first} to ${stay.last}`;
  const bench = `${stay.bench.toFixed(1)} on ${yours ? "your" : "the"} bench`;
  return `${who}, ${weeks}: started ${stay.started}, ${stay.points.toFixed(1)} points; ${bench}.`;
}

function Told(props: { readonly path: PlayerPathOut }): JSX.Element {
  const { steps, stays, teamNames, mine } = props.path;
  if (steps.length === 0) return <p class="otv-note">{NEVER}</p>;
  const named: Named = (team) => (team === mine ? "you" : (teamNames[team] ?? `Team ${team}`));
  return (
    <>
      <ol aria-label="His moves">
        {steps.map((step, at) => (
          <li key={at}>
            <span class="otv-log-did">{stepWords(step, named)}</span>
          </li>
        ))}
      </ol>
      {stays.length > 0 && (
        <ol aria-label="What he did for each team">
          {stays.map((stay) => (
            <li key={`${stay.team} ${stay.first}`}>
              <span class="otv-log-did">{stayWords(stay, named, mine)}</span>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

/** Yahoo's history isn't read for this. */
export const hasPath = (platform: Platform): boolean => platform !== "yahoo";

export function InLeague(props: PathProps): JSX.Element {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  // A ref: two toggles can come before the next drawing.
  const asked = useRef(false);
  const ask = (): void => {
    asked.current = true;
    setLoaded(null);
    void loadPath(props).then(setLoaded);
  };
  return (
    <details
      class="otv-log otv-path"
      onToggle={(e) => e.currentTarget.open && !asked.current && ask()}
    >
      <summary>In your league</summary>
      {asked.current && loaded === null && (
        <p class="otv-note" role="status">
          Reading your league…
        </p>
      )}
      {loaded?.kind === "none" && <p class="otv-note">{loaded.message}</p>}
      {loaded?.kind === "problem" && (
        <Problem what="his moves" message={loaded.message} onRetry={ask} />
      )}
      {loaded?.kind === "ok" && <Told path={loaded.path} />}
    </details>
  );
}
