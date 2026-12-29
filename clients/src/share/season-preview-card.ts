/** The Season preview as a picture (issue #2714): each team with its chance of the
 * playoffs, or its projected wins where nobody has playoffs. */
import type { SeasonPreviewOut } from "../core/api.gen";
import { inOrder, percent } from "../league/season-preview-words";
import {
  APP_NAME,
  background,
  cleanName,
  COLOR,
  fit,
  foot,
  MARGIN,
  put,
  WIDTH,
  type Card,
} from "./canvas";

const TOP = 300;
const BOTTOM = 1150;
const WIDEST = 64;
const NAME = WIDTH - 2 * MARGIN - 200;

export function seasonPreviewCard(preview: SeasonPreviewOut): Card {
  const teams = inOrder(preview);
  const rows = teams.map((team) => ({
    name: cleanName(team.name) || `Team ${team.team}`,
    value: team.playoffs === null ? `${team.wins} wins` : percent(team.playoffs),
    share: team.playoffs ?? 0,
  }));
  const said = preview.playoffTeams === null ? "Projected wins" : "Chance of the playoffs";
  return {
    alt: `${APP_NAME} season preview. ${said}: ${rows.map((r) => `${r.name} ${r.value}`).join(", ")}.`,
    fileName: "handcuff-season-preview.png",
    draw: (x) => {
      const each = Math.min(WIDEST * 2, (BOTTOM - TOP) / rows.length);
      const size = Math.min(48, each * 0.55);
      background(x, COLOR.surface);
      put(x, "Season preview", 84, MARGIN, 160, COLOR.amber);
      put(x, said, 40, MARGIN, 230, COLOR.muted, { weight: 600 });
      rows.forEach((row, i) => {
        const y = TOP + each * i;
        const [name, px] = fit(x, row.name, size, 24, NAME);
        put(x, name, px, MARGIN, y + size, COLOR.text);
        put(x, row.value, size, WIDTH - MARGIN, y + size, COLOR.gold, { align: "right" });
        x.fillStyle = COLOR.line;
        x.fillRect(MARGIN, y + size + 8, WIDTH - 2 * MARGIN, 6);
        x.fillStyle = COLOR.amber;
        x.fillRect(MARGIN, y + size + 8, (WIDTH - 2 * MARGIN) * row.share, 6);
      });
      put(x, "From projected points, before week 1.", 32, MARGIN, 1180, COLOR.muted, {
        weight: 600,
      });
      foot(x);
    },
  };
}
