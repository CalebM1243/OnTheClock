/** "Share my week" (issue #2232): the games that have finished, a tick or a cross on each
 * pick. A game not yet played is not on it, so it gives nothing away. */
import type { PickGame, PicksOut } from "../core/api.gen";
import { outcome, scored, weekName } from "../picks/words";
import { APP_NAME, background, COLOR, foot, light, MARGIN, put, WIDTH, type Card } from "./canvas";

export interface PicksData {
  readonly week: string;
  readonly score: string;
  readonly rows: readonly {
    readonly pick: string;
    readonly game: string;
    readonly right: boolean;
  }[];
}

/** `null` while none of your picks has a result. */
export function picksData(picks: PicksOut): PicksData | null {
  const rows = picks.games.flatMap((g: PickGame) => {
    const how = outcome(g);
    if (how !== "Right" && how !== "Wrong") return [];
    return [{ pick: g.pick ?? "", game: `${g.away} at ${g.home}`, right: how === "Right" }];
  });
  if (rows.length === 0) return null;
  return { week: weekName(picks.week), score: scored(picks.thisWeek), rows };
}

const TOP = 330;
const BOTTOM = 1200;

export function picksCard(data: PicksData): Card {
  const list = data.rows.map((r) => `${r.pick} ${r.right ? "right" : "wrong"}`).join(", ");
  return {
    alt: `${APP_NAME} picks card. ${data.week}: ${data.score}. ${list}.`,
    fileName: "handcuff-picks.png",
    kind: "picks",
    draw: (x) => {
      background(x, COLOR.surface);
      light(x, { strength: 0.34 });
      put(x, `My picks, ${data.week}`, 56, MARGIN, 142, COLOR.amber);
      put(x, data.score, 60, MARGIN, 236, COLOR.text);
      // Two columns past eight games.
      const columns = data.rows.length > 8 ? 2 : 1;
      const each = Math.ceil(data.rows.length / columns);
      const step = Math.min(108, (BOTTOM - TOP) / each);
      data.rows.forEach((row, n) => {
        const left = MARGIN + Math.floor(n / each) * ((WIDTH - 2 * MARGIN) / columns);
        const y = TOP + (n % each) * step + step / 2;
        put(x, row.right ? "✓" : "✗", 56, left, y, row.right ? COLOR.amber : COLOR.muted);
        put(x, row.pick, 56, left + 76, y, COLOR.text);
        put(x, row.game, 36, left + 220, y, COLOR.muted, { weight: 600 });
      });
      foot(x);
    },
  };
}
