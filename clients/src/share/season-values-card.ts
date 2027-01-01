/** The picture of the top five steals, busts or undrafted players (issue #2183). */
import type { SeasonValueOut, SeasonValuesOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { figure, type Shown } from "../season-values/model";
import {
  background,
  box,
  cleanName,
  COLOR,
  fitted,
  foot,
  light,
  MARGIN,
  put,
  WIDTH,
  type Card,
} from "./canvas";

export interface ValuesData {
  readonly values: SeasonValuesOut;
  readonly shown: Shown;
  readonly players: readonly SeasonValueOut[];
}

const TITLES = { steals: "Steals", busts: "Busts", undrafted: "Nobody drafted them" } as const;
const ROW = 170;
const TOP = 280;

/** "Picked 74th, finished 3rd RB". */
export function under(player: SeasonValueOut): string {
  const finished = `finished ${ordinal(player.finishedRank)} ${player.position}`;
  return player.pick === null
    ? `Not drafted, ${finished}`
    : `Picked ${ordinal(Math.round(player.pick))}, ${finished}`;
}

export function seasonValuesCard(data: ValuesData): Card {
  const { values, shown, players } = data;
  const title = TITLES[shown.tab];
  const where = shown.position === "all" ? "" : ` · ${shown.position}`;
  const round = shown.round === 0 || shown.tab === "undrafted" ? "" : ` · round ${shown.round}`;
  const about = `${values.season} season${where}${round}`;
  return {
    alt: `${title}, ${about}: ${players.map((p) => p.name).join(", ")}.`,
    fileName: `handcuff-${shown.tab}-${values.season}.png`,
    draw: (x) => {
      background(x);
      light(x, { strength: 0.14 });
      fitted(x, title, MARGIN, 160, COLOR.text, { max: 104, min: 60, width: WIDTH - 2 * MARGIN });
      put(x, about, 40, MARGIN, 220, COLOR.muted, { weight: 600 });
      players.slice(0, 5).forEach((player, i) => {
        const top = TOP + i * ROW;
        box(x, [MARGIN, top, WIDTH - 2 * MARGIN, ROW - 16], 24, COLOR.raised);
        const width = WIDTH - 2 * MARGIN - 260;
        const how = { max: 62, min: 40, width };
        fitted(x, cleanName(player.name), MARGIN + 32, top + 76, COLOR.text, how);
        fitted(x, under(player), MARGIN + 32, top + 126, COLOR.soft, {
          max: 36,
          min: 28,
          width,
          weight: 600,
        });
        put(x, figure(player), 68, WIDTH - MARGIN - 32, top + 100, COLOR.gold, { align: "right" });
      });
      foot(x);
    },
  };
}
