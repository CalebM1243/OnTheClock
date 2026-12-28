/** Where each logo goes on the chart: pace across (faster to the right), pass share up,
 * with logos that would cover each other moved apart. */
export interface Point {
  readonly team: string;
  readonly pace: number;
  readonly passShare: number;
}

export interface Placed {
  readonly team: string;
  readonly x: number;
  readonly y: number;
}

export const WIDTH = 320;
export const HEIGHT = 300;
export const RADIUS = 11;
const PASSES = 60;

const clamp = (value: number, most: number): number =>
  Math.min(Math.max(value, RADIUS), most - RADIUS);

function scale(values: readonly number[], to: number): (value: number) => number {
  const low = Math.min(...values);
  const span = Math.max(...values) - low;
  return (value) => (span === 0 ? to / 2 : RADIUS + ((value - low) / span) * (to - 2 * RADIUS));
}

/** One pass pushes every overlapping pair apart; `false` when none overlapped. */
function nudge(at: { x: number; y: number }[]): boolean {
  let moved = false;
  for (let i = 0; i < at.length; i += 1) {
    for (let j = i + 1; j < at.length; j += 1) {
      const a = at[i] as { x: number; y: number };
      const b = at[j] as { x: number; y: number };
      const apart = Math.hypot(b.x - a.x, b.y - a.y);
      const short = 2 * RADIUS - apart;
      if (short <= 0.5) continue;
      moved = true;
      const [dx, dy] = apart === 0 ? [1, 0] : [(b.x - a.x) / apart, (b.y - a.y) / apart];
      a.x = clamp(a.x - (dx * short) / 2, WIDTH);
      a.y = clamp(a.y - (dy * short) / 2, HEIGHT);
      b.x = clamp(b.x + (dx * short) / 2, WIDTH);
      b.y = clamp(b.y + (dy * short) / 2, HEIGHT);
    }
  }
  return moved;
}

export function place(points: readonly Point[]): readonly Placed[] {
  const across = scale(
    points.map((p) => -p.pace),
    WIDTH,
  );
  const up = scale(
    points.map((p) => p.passShare),
    HEIGHT,
  );
  const at = points.map((p) => ({ x: across(-p.pace), y: HEIGHT - up(p.passShare) }));
  for (let pass = 0; pass < PASSES; pass += 1) if (!nudge(at)) break;
  return points.map((p, i) => ({ team: p.team, ...(at[i] as { x: number; y: number }) }));
}
