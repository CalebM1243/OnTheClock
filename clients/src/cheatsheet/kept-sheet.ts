/** The cheat sheet as one finished page, kept on the phone for a draft with no signal
 * (#1985): no script, no picture, no outside address, its own short styles for a dark and a
 * light screen. Pure: the sheet on the screen goes in, HTML comes out, every name escaped. */
import { bothPoints } from "../calls/calls";
import { keptWord } from "./kept";
import { entryFacts, unknownWords, type Listed } from "./my-list";
import { priceText, type PositionTiers, type Row, type Window } from "./sheet";

export interface KeptSheet {
  /** "Sunday Crew, pick 3". */
  readonly title: string;
  /** The draft in a line or two, and anything the sheet says about its numbers. */
  readonly facts: readonly string[];
  /** When it was made, written in full. */
  readonly made: string;
  readonly auction: boolean;
  readonly groups: readonly PositionTiers[];
  readonly windows: readonly Window[];
  /** A rookie draft's one list, best first; empty otherwise. */
  readonly placed: readonly Row[];
  readonly notes: readonly string[];
  /** An auction's money plan, a line a spot; empty otherwise. */
  readonly money?: readonly string[];
  /** The sheet as a spreadsheet, saved from the kept page itself: no script, no signal. */
  readonly file: { readonly name: string; readonly text: string };
  /** "My list" (#2538); absent or empty, nothing of it is written. */
  readonly mine?: Listed;
  /** The person's own mark on a player. */
  readonly markOf: (row: Row) => "target" | "avoid" | undefined;
}

const ENTITIES: Readonly<Record<string, string>> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

const escaped = (text: string): string => text.replace(/[&<>"']/g, (c) => ENTITIES[c] ?? c);

const paragraphs = (lines: readonly string[]): string =>
  lines.map((line) => `<p>${escaped(line)}</p>`).join("");

const MARKS = {
  target: '<b aria-label="on my list">★</b> ',
  avoid: '<b aria-label="avoid">✕</b> ',
} as const;

function player(row: Row, sheet: KeptSheet, position = false): string {
  const mark = sheet.markOf(row);
  const about = [row.team, position ? row.position : null].filter((part) => part !== null);
  const injury = row.injury === undefined || row.injury === null ? "" : ` (${row.injury})`;
  const price =
    sheet.auction && row.price !== null ? ` <em>${priceText(row.price, row.bidUpTo)}</em>` : "";
  const call =
    row.call === undefined
      ? ""
      : ` <small><b aria-label="your own call">◆</b> ${bothPoints(row)}</small>`;
  return (
    (mark === undefined ? "" : MARKS[mark]) +
    escaped(row.name) +
    (row.kept === undefined ? "" : ` <em>${keptWord(row)}</em>`) +
    (about.length === 0 && injury === ""
      ? ""
      : ` <small>${escaped(about.join(" ") + injury)}</small>`) +
    call +
    price
  );
}

const items = (rows: readonly Row[], sheet: KeptSheet): string =>
  rows.map((row) => `<li>${player(row, sheet)}</li>`).join("");

function position(group: PositionTiers, sheet: KeptSheet): string {
  const tiers = group.tiers.map(
    (tier) => `<h3>Tier ${tier.number}</h3><ul>${items(tier.rows, sheet)}</ul>`,
  );
  const out = group.out.length === 0 ? "" : `<h3>Injured</h3><ul>${items(group.out, sheet)}</ul>`;
  return `<section id="${group.position}"><h2>${group.position}</h2>${tiers.join("")}${out}</section>`;
}

const names = (rows: readonly Row[], sheet: KeptSheet): string =>
  rows.map((row) => player(row, sheet)).join(", ") || "–";

function picks(sheet: KeptSheet): string {
  if (sheet.windows.length === 0) return "";
  const lines = sheet.windows.map(
    (w) =>
      `<h3>${w.round}.${String(w.roundPick).padStart(2, "0")} <small>#${w.pickNo}</small></h3>` +
      `<p>Take here: ${names(w.targets, sheet)}</p><p>If he falls: ${names(w.ifFalls, sheet)}</p>`,
  );
  return `<section id="picks"><h2>Your picks</h2>${lines.join("")}</section>`;
}

function byPlace(sheet: KeptSheet): string {
  if (sheet.placed.length === 0) return "";
  const rows = sheet.placed.map((row) => `<li>${player(row, sheet, true)}</li>`);
  return `<section id="place"><h2>By place</h2><ol>${rows.join("")}</ol></section>`;
}

function myList(sheet: KeptSheet): string {
  const { entries, unknown } = sheet.mine ?? { entries: [], unknown: 0 };
  if (entries.length === 0 && unknown === 0) return "";
  const rows = entries.map((e) => {
    const price = e.price === null ? "" : priceText(e.price, e.bidUpTo);
    const note = e.note === "" ? "" : ` · ${escaped(e.note)}`;
    return `<li>${escaped(e.name)} <small>${escaped(entryFacts(e, sheet.auction, price))}${note}</small></li>`;
  });
  const rest = unknown === 0 ? "" : paragraphs([unknownWords(unknown)]);
  return `<section id="mine"><h2>My list</h2><ol>${rows.join("")}</ol>${rest}</section>`;
}

function money(sheet: KeptSheet): string {
  if (sheet.money === undefined || sheet.money.length === 0) return "";
  return `<section id="money"><h2>Your money</h2>${paragraphs(sheet.money)}</section>`;
}

function jumps(sheet: KeptSheet): string {
  const links = sheet.groups.map((g) => `<a href="#${g.position}">${g.position}</a>`);
  const listed = (sheet.mine?.entries.length ?? 0) + (sheet.mine?.unknown ?? 0);
  if (listed > 0) links.unshift('<a href="#mine">List</a>');
  if (sheet.windows.length > 0) links.push('<a href="#picks">Picks</a>');
  if ((sheet.money?.length ?? 0) > 0) links.push('<a href="#money">Money</a>');
  return `<nav aria-label="Jump to">${links.join("")}</nav>`;
}

const STYLE = `
:root { color-scheme: dark light; --bg: #1a1210; --text: #f8f1e6; --muted: #c0ae9b; --line: #4a3a30; }
@media (prefers-color-scheme: light) { :root { --bg: #fffdf9; --text: #2a1911; --muted: #66513f; --line: #d9cbb8; } }
body { margin: 0; padding: max(16px, env(safe-area-inset-top)) 16px max(32px, env(safe-area-inset-bottom)); background: var(--bg); color: var(--text); font: 16px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 640px; margin: 0 auto; }
h1 { margin: 0 0 4px; font-size: 24px; line-height: 1.2; overflow-wrap: anywhere; }
h2 { margin: 24px 0 4px; font-size: 20px; border-bottom: 2px solid var(--text); }
h3 { margin: 10px 0 0; font-size: 14px; color: var(--muted); }
p { margin: 2px 0; }
ul, ol { margin: 0; padding: 0; list-style-position: inside; }
ul { list-style: none; }
li { padding: 3px 0; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
small { color: var(--muted); }
em { font-style: normal; font-weight: 700; }
a { color: inherit; }
.save { display: inline-flex; align-items: center; min-height: 44px; font-weight: 700; }
nav { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 12px; position: sticky; top: 0; padding: 4px 0; background: var(--bg); }
nav a { flex: 1 0 44px; min-height: 44px; display: flex; align-items: center; justify-content: center; border: 1px solid var(--line); border-radius: 8px; font-weight: 700; text-decoration: none; }
section { scroll-margin-top: 56px; }
footer { margin-top: 24px; color: var(--muted); font-size: 14px; }
footer a { display: inline-block; min-height: 44px; line-height: 44px; }
`;

export function keptHtml(sheet: KeptSheet): string {
  return (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">' +
    `<title>Cheat sheet · Handcuff</title><style>${STYLE}</style></head><body><main>` +
    `<h1>${escaped(sheet.title)}</h1><p><strong>Made ${escaped(sheet.made)}</strong></p>` +
    paragraphs(sheet.facts) +
    `<p><a class="save" download="${escaped(sheet.file.name)}" ` +
    `href="data:text/csv;charset=utf-8,${encodeURIComponent(sheet.file.text)}">Save as a spreadsheet</a></p>` +
    jumps(sheet) +
    myList(sheet) +
    picks(sheet) +
    byPlace(sheet) +
    sheet.groups.map((group) => position(group, sheet)).join("") +
    money(sheet) +
    `<footer>${paragraphs(sheet.notes)}<p>Players in a tier are about equal. ` +
    "This sheet is kept on your phone and holds the numbers of the moment it was made.</p>" +
    '<p><a href="cheatsheet/">Back to Handcuff</a></p></footer></main></body></html>'
  );
}
