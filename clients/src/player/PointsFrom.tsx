/**
 * What a player's points in one week are made of
 * (`GET .../players/{player}/weeks/{week}/points`): a line for each stat the league pays
 * for, and the total under them. Its script comes at the first tap on a week's points.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PointsFrom as Answer } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request } from "../league/load";
import type { PlayerPlace } from "./load";

const NOTHING = "His points for that week can’t be taken apart.";

/** Two places when a part needs them (a passing yard is 0.04), else one: "6.0", "10.52". */
export const paid = (points: number): string => points.toFixed(2).replace(/0$/, "");

type Loaded =
  | { readonly kind: "ok"; readonly answer: Answer }
  | { readonly kind: "problem"; readonly message: string };

function looksRight(body: unknown): body is Answer {
  return typeof body === "object" && body !== null && Array.isArray((body as Answer).parts);
}

async function load(
  place: PlayerPlace,
  leagueId: string,
  playerId: string,
  week: number,
): Promise<Loaded> {
  const path =
    `/api/v1/${place.platform}/leagues/${encodeURIComponent(leagueId)}` +
    `/players/${encodeURIComponent(playerId)}/weeks/${week}/points`;
  const got = await request<Loaded>(
    place.fetch,
    place.serverUrl,
    place.token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOTHING);
      const body = await answer.json();
      return looksRight(body)
        ? { kind: "ok", answer: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    LOAD_TIMEOUT_MS,
  );
  if (got.kind === "ok") return got;
  // A key asked for, or a league gone stale: the view above says so in its own words.
  return { kind: "problem", message: "message" in got ? got.message : NOTHING };
}

function Parts(props: { readonly answer: Answer; readonly soFar: boolean }): JSX.Element {
  const { parts, total, differs } = props.answer;
  if (total === null) return <p>{NOTHING}</p>;
  return (
    <>
      <dl>
        {parts.map((part) => (
          <div key={part.what}>
            <dt>{part.what}</dt>
            <dd>{paid(part.points)}</dd>
          </div>
        ))}
        <div class="otv-parts-total">
          <dt>{props.soFar ? "So far" : "Total"}</dt>
          <dd>{paid(total)}</dd>
        </div>
      </dl>
      {differs && <p>The site counts it a little differently.</p>}
    </>
  );
}

export function PointsFrom(props: {
  readonly place: PlayerPlace;
  readonly leagueId: string;
  readonly playerId: string;
  readonly week: number;
  readonly soFar: boolean;
}): JSX.Element {
  const { place, leagueId, playerId, week } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void load(place, leagueId, playerId, week).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [leagueId, playerId, week]);
  let inside = <p>Reading his points…</p>;
  if (loaded !== null)
    inside =
      loaded.kind === "ok" ? (
        <Parts answer={loaded.answer} soFar={props.soFar} />
      ) : (
        <p>{loaded.message}</p>
      );
  return (
    <div class="otv-parts" role="status" aria-label={`Week ${week} points`}>
      {inside}
    </div>
  );
}
