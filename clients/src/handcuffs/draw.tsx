/**
 * The handcuffs page drawn at build time (`scripts/drawn-page-plugin.mjs`): everything but
 * the 32 rows, which change daily. One row is drawn with marks in place of its words, for
 * the server to fill (backend `handcuffs/page.py`).
 */
import { renderToString } from "preact-render-to-string";

import type { Drawing } from "../site/drawn";
import { HandcuffsPage, TeamRow } from "./HandcuffsPage";
import { PAGE_CSS } from "./page-css";

const MARKS = {
  team: "QQQ",
  name: "__NAME__",
  logo: "qqq",
  starter: "__STARTER__",
  backup: "__BACKUP__",
  // The server fills words, not ids: the script draws the names with theirs.
  starterId: null,
  backupId: null,
  starterSleeperId: null,
  backupSleeperId: null,
};

export function draw(): Drawing {
  return {
    html: renderToString(<HandcuffsPage list={null} />),
    css: PAGE_CSS,
    data: { row: renderToString(<TeamRow team={MARKS} />) },
  };
}
