/** One player's value over the days the server kept, loaded when his row is opened. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DynastyValuePoint, TradeFormat } from "../core/api.gen";
import { Loading } from "../league/Loading";
import { type DynastyFetch, loadLine, type LoadedLine } from "./load";

const WIDTH = 240;
const HEIGHT = 48;
const PAD = 3;

export interface Server {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: DynastyFetch;
}

/** "December 28" for "2026-12-28". */
export function dayText(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** The line's corners, the oldest day at the left. */
export function corners(points: readonly DynastyValuePoint[]): string {
  const values = points.map((p) => p.value);
  const low = Math.min(...values);
  const span = Math.max(...values) - low || 1;
  const step = (WIDTH - 2 * PAD) / Math.max(1, points.length - 1);
  return points
    .map((p, i) => {
      const y = HEIGHT - PAD - ((p.value - low) / span) * (HEIGHT - 2 * PAD);
      return `${(PAD + i * step).toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

export function ValueLine(props: {
  readonly playerId: string;
  readonly format: TradeFormat;
  readonly server: Server;
}): JSX.Element {
  const { playerId, format, server } = props;
  const [line, setLine] = useState<LoadedLine | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLine(null);
    void loadLine(server.fetch, server.serverUrl, server.token, playerId, format).then((got) => {
      if (live) setLine(got);
    });
    return () => {
      live = false;
    };
  }, [server.fetch, server.serverUrl, server.token, playerId, format, attempt]);

  if (line === null) return <Loading shape="rows">Loading his line…</Loading>;
  if (line.kind !== "ok") {
    return (
      <p class="ots-meaning">
        His line can't be read right now.{" "}
        <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </p>
    );
  }
  const { points } = line.line;
  const first = points[0];
  const last = points[points.length - 1];
  if (first === undefined || last === undefined || points.length < 2)
    return <p class="ots-meaning">Not enough days yet to draw his line.</p>;
  return (
    <div class="otdy-line-box">
      <svg class="otdy-spark" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true">
        <polyline class="otdy-line" points={corners(points)} />
      </svg>
      <p class="ots-meaning">
        {dayText(first.day)}: place {first.place}, value {first.value.toFixed(0)}.{" "}
        {dayText(last.day)}: place {last.place}, value {last.value.toFixed(0)}.
      </p>
    </div>
  );
}
