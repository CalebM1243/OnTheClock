import { FIX_CSS } from "./fix-row.styles";
import { CALM_CSS } from "./calm";
import { MARKED_CSS } from "./marked.styles";
import { WIDE_FROM } from "../site/wide";
import { GOAL_CSS } from "./goal-line.styles";

/** The styles of the This week tab: the matchup card, the job rows, the sureness fold, the
 * loading shapes and, from 900 px wide, the two columns. */
export const WEEK_CSS = `${GOAL_CSS}${MARKED_CSS}
.otl-weekpage, .otl-weekmain, .otl-weekside { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-weekpage h2, .otl-calm h2 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
@media (min-width: 900px) {
  .otl-weekside { gap: var(--ot-space-4); }
  .otl-weekpage[data-wide="true"] { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--ot-space-4); align-items: start; }
  .otl-weekpage[data-wide="true"] > :is(.otl-underfoot, .otl-weeknotice, .otl-missed, .otl-match, .otjn, .otl-lastweek, .otl-claims, .otl-over) { grid-column: 1 / -1; }
}
/* Your claims: one row that opens in place. */
.ots-frame details.otl-claims { padding: 0 var(--ot-space-4); border: 1px solid var(--ot-line); font-size: inherit; }
.ots-frame details.otl-claims[open] { padding-bottom: var(--ot-space-4); }
.ots-frame details.otl-claims > summary { min-height: 44px; color: inherit; font-weight: 700; overflow-wrap: anywhere; }
.otl-claims > .otl-over-list { margin-top: var(--ot-space-1); font-size: var(--ot-text-sm); }
.ots-card.otl-claims .otl-note { margin: 0; }
.otl-claims-all { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: var(--ot-control); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; }
.otl-weekpage > .otl-missed { margin: 0; }
.otl-missed a { display: inline-block; padding: 12px 0; margin: -12px 0; }
/* The matchup is the page's scoreboard: amber light from your corner, the two scores its one big figure. */
.otl-match { position: relative; isolation: isolate; background: linear-gradient(var(--ot-lead-top), var(--ot-surface)); }
/* The light is a layer of its own, so it can come up and go down: brighter while you lead, out while you are behind. */
.otl-match::before { content: ""; position: absolute; inset: 0; z-index: -1; border-radius: var(--ot-radius-lg); background: radial-gradient(110% 150% at 0 0, color-mix(in srgb, var(--ot-accent) 46%, transparent), transparent 66%); opacity: .4; pointer-events: none; transition: opacity .4s ease-out; }
.otl-match[data-ahead="true"]::before { opacity: .85; }
.otl-match[data-ahead="false"]::before, .otl-match[data-won="false"]::before { opacity: 0; }
/* Once games are on, a phone has room beside the week for the score line only; the card itself is further down. */
@media (max-width: 599px) { .otl-match:not([data-stage="before"]) .otl-alertlink { display: none; } }
/* A win is lit; a loss is left plain. Once it is final the loser's score steps back. */
.otl-match[data-won="true"] { background: conic-gradient(from 200deg at 0 0, transparent 64deg, color-mix(in srgb, var(--ot-accent) 10%, transparent) 64deg 70deg, transparent 70deg 78deg, color-mix(in srgb, var(--ot-accent) 8%, transparent) 78deg 88deg, transparent 88deg), linear-gradient(var(--ot-lead-top), var(--ot-surface)); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ot-accent-mark) 45%, transparent), var(--ot-lead-shadow); }
.otl-match[data-won="true"]::before { opacity: 1; }
.otl-match[data-won="true"] .otl-mside[data-you="false"] .otl-mside-pts, .otl-match[data-won="false"] .otl-mside[data-you="true"] .otl-mside-pts { color: var(--ot-muted); }
/* The title, once a year: the whole card in amber, with the cup. The cup goes, and its room with it, where larger text needs the width. */
.otl-match.otl-match[data-title] { background: conic-gradient(from 200deg at 0 0, transparent 58deg, rgb(255 255 255 / .22) 58deg 66deg, transparent 66deg 74deg, rgb(255 255 255 / .16) 74deg 86deg, transparent 86deg), var(--ot-accent); box-shadow: var(--ot-lead-shadow); color: var(--ot-accent-ink); }
.otl-match.otl-match[data-title]::before { inset: 52px var(--ot-space-4) auto auto; width: clamp(0px, (100% - 148px - 175 * var(--ot-u)) * 999, 104px); height: 104px; border-radius: 0; background: var(--ot-accent-ink); opacity: 1; -webkit-mask: var(--cup) center / contain no-repeat; mask: var(--cup) center / contain no-repeat; --cup: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M10 14.66V17a1 1 0 0 1-1 1 2 2 0 0 0-2 2v2M14 14.66V17a1 1 0 0 0 1 1 2 2 0 0 1 2 2v2M17.916 10H19.5A2.5 2.5 0 0 0 22 7.5V5a1 1 0 0 0-1-1h-3M4 22h16M6 9a6 6 0 0 0 12 0V3a1 1 0 0 0-1-1H7a1 1 0 0 0-1 1zM6.084 10H4.5A2.5 2.5 0 0 1 2 7.5V5a1 1 0 0 1 1-1h3'/%3E%3C/svg%3E"); }
.ots-card.otl-match[data-title] :is(p, h2, strong, a, .otl-match-head > :not(.otl-stage), .otl-mside-pts, .otl-mside-name), .ots-frame .otl-match.otl-match[data-title] button { color: var(--ot-accent-ink); }
.otl-match[data-title] .otl-stage { background: var(--ot-accent-ink); color: var(--ot-accent); }
.otl-match[data-title] .otl-mside[data-you="true"] .otl-crest { --ring: var(--ot-accent-ink); }
.ots-card.otl-match[data-title] .otl-odds-line { min-height: 118px; padding-right: clamp(0px, (100% - 116px - 175 * var(--ot-u)) * 999, 116px); font-weight: 600; }
.ots-card.otl-match[data-title][data-stage="final"] .otl-odds-line strong { font-size: var(--ot-text-big); line-height: .95; text-wrap: balance; }
.otl-match[data-title] > .otl-odds-line { order: 1; } .otl-match[data-title] > .otl-msides { order: 2; } .otl-match[data-title] > :is(.otl-note, .otl-preview-link, .otl-seeboth) { order: 3; }
.otl-match[data-title][data-won] .otl-mside[data-you] .otl-mside-pts { font-size: var(--ot-text-title); color: inherit; }
.otl-match { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-match p, .otl-match h2 { margin: 0; }
.ots-frame .otl-seeboth { align-self: flex-end; display: inline-flex; align-items: center; gap: 2px; min-height: 28px; margin: calc(-1 * var(--ot-space-2)) -4px calc(-1 * var(--ot-space-2)) 0; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ots-frame .otl-preview-link { align-self: flex-start; display: inline-flex; align-items: center; gap: 2px; min-height: 44px; margin: calc(-1 * var(--ot-space-2)) 0; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-seeboth::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-lg); transition: background-color var(--ot-fast); }
.otl-seeboth:focus-visible { outline: none; }
.otl-seeboth:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-seeboth:active::after { background: color-mix(in srgb, var(--ot-text) 6%, transparent); transition-duration: 0s; }
.otl-match:has(> .otl-seeboth) :is(a, button:not(.otl-seeboth)) { position: relative; z-index: 1; }
.otl-under { display: contents; }
.otl-under[hidden] { display: none; }
.otl-match-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-1) var(--ot-space-3); min-height: 24px; }
.ots-card .otl-match-week { flex: none; max-width: 100%; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; color: var(--ot-text); }
.otl-match-proj { display: none; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-stage { flex: none; white-space: nowrap; padding: 3px 10px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; }
/* A time in the tag is longer than its other words: with large text it takes two lines. */
.otl-stage[data-read] { flex: 0 1 auto; min-width: 0; white-space: normal; }
.ots-card .otl-round-note { flex: 0 0 100%; max-width: none; margin: 0; color: var(--ot-text-2); }
/* Nothing to see in it, or only the line for screen readers: it takes no gap. */
.otl-weeknotice:not(:has(> :not(.otl-sr))) { position: absolute; }
.otl-weeknotice p { margin: 0; }
.otl-stage[data-held] { visibility: hidden; }
/* An ESPN league between two reads: the scores are our own count, said beside the stage. */
.otl-counted { flex: none; white-space: nowrap; padding: 2px 9px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-match-head:has(> .otl-counted) > .otl-stage { margin-left: auto; }
.otl-match[data-title] .otl-counted { border-color: currentColor; }
.otl-match[data-stage="live"] .otl-stage { background: var(--ot-good-bg); color: var(--ot-good); }
.otl-match[data-stage="live"] .otl-stage[data-ahead="false"] { background: var(--ot-raised); color: var(--ot-text); }
.otl-match[data-stage="live"] .otl-stage[data-ahead="false"]::before { background: var(--ot-good); }
.otl-match[data-stage="live"] .otl-stage::before { content: ""; display: inline-block; width: 7px; height: 7px; margin-right: 6px; border-radius: 50%; background: currentColor; vertical-align: 1px; }
/* Side by side while both scores fit, one under the other when the text is set large. */
.otl-msides { display: flex; flex-wrap: wrap; align-items: stretch; gap: var(--ot-space-2); min-width: 0; }
/* The names take what one side is higher than the other, so the two scores share a line. */
.otl-mside { display: grid; grid-template: minmax(32px, 1fr) auto auto / auto minmax(0, 1fr); gap: var(--ot-space-1) var(--ot-space-2); align-items: center; min-width: 0; flex: 1 1 7.5em; }
.otl-crest { --ring: var(--ot-line-strong); grid-area: 1 / 1; display: flex; align-items: center; justify-content: center; box-sizing: border-box; width: 32px; height: 32px; border-radius: 50%; border: 2px solid var(--ring); background: var(--ot-raised); color: var(--ot-text-2); font-family: var(--ot-font-head); font-size: var(--ot-text-sm); font-weight: 700; line-height: 1; }
.otl-mside > [data-team] { grid-area: 1 / 1; }
.otl-crest::after { content: attr(data-letters); }
.otl-mside[data-you="true"] .otl-crest { --ring: var(--ot-accent-mark); background: var(--ot-accent-bg); color: var(--ot-accent-text); }
/* Whole, on two lines where it needs them; only a longer one is cut. */
.otl-mside-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; text-wrap: balance; max-width: 100%; font-weight: 650; line-height: 1.2; }
.otl-mside-pts { grid-column: 1 / -1; font-family: var(--ot-font-head); font-size: var(--ot-text-big); line-height: 0.9; font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-mside-under { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-mside:last-child:not(:first-child) { grid-template-columns: minmax(0, 1fr) auto; text-align: right; justify-items: end; }
/* A cut name shows its dots in the gap before the disc: at the right edge they would be hidden. */
.otl-mside:last-child:not(:first-child) .otl-mside-name { padding-right: .5em; margin-right: -.5em; }
.otl-mside:last-child:not(:first-child) .otl-crest { grid-area: 1 / 2; }
.otl-mside:last-child:not(:first-child) > [data-team] { grid-area: 1 / 2; }
.otl-mside:last-child:not(:first-child) .otl-mside-name { grid-area: 1 / 1; }
.otl-vs { flex: none; align-self: center; }
@media (max-width: 520px) {
  .otl-match { gap: var(--ot-space-2); }
  .otl-msides { gap: var(--ot-space-2); }
  /* Between the scores, taking no room from the names above them (a word of 14 letters then fits at 390 px). */
  .otl-vs { width: 0; margin-inline: calc(var(--ot-space-2) / -2); overflow: visible; display: flex; justify-content: center; }
  /* The matchup, the jobs and the amber button fit one screen: tighter rows. */
  .otl-weekpage, .otl-weekmain { gap: var(--ot-space-2); }
  .otl-weekpage .otl-match[data-stage="before"] .otl-mside-under { display: none; }
  .otl-weekpage .otl-match-proj { display: inline; }
  .ots-frame .otl-weekmain .otl-job { gap: 4px var(--ot-space-3); padding: 6px 0; }
  .ots-frame .otl-weekmain .otl-jobs > li:first-child > .otl-job { padding-top: 0; }
  .otl-weekmain .otl-job-main { gap: var(--ot-space-1); }
  .otl-weekmain .otl-half-words { gap: 0; }
  .ots-card .otl-group { margin-top: 0; }
  .ots-card.otl-match { gap: var(--ot-space-1); }
  /* The first job's name and points stand over the bottom bar when the page opens. */
  .otl-weekpage > .otl-match > .otl-note:not([data-names]):has(+ .otl-seeboth) { padding-right: max(0px, 9.5em - var(--ot-large)); }
  .ots-frame .otl-weekpage > .otl-match > .otl-note:not([data-names]) + .otl-seeboth { margin-block: min(0px, var(--ot-large) - 24px - var(--ot-space-1)) -4px; }
  .ots-frame .otl-weekmain > .otl-week:not(.otl-flat) { padding-top: var(--ot-space-3); gap: var(--ot-space-1); }
  /* How old the answer is stands in the fold ("About these numbers"); here it is only read out. */
  .otl-weeknotice:not(:has(> div)) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}
/* "Read the preview" and "See both lineups" end the card on one line where both fit
   (259 px at the usual text size); else each keeps its own. */
@media (max-width: 899px) {
  .ots-frame .otl-weekpage > .otl-match > .otl-preview-link + .otl-seeboth { margin-top: clamp(-40px, (259 * var(--ot-u) - 100%) * 99, -1 * var(--ot-space-2)); }
}
@media (max-width: 520px) {
  .ots-frame .otl-weekpage > .otl-match > .otl-preview-link + .otl-seeboth { margin-top: clamp(-32px, (259 * var(--ot-u) - 100%) * 99, -1 * var(--ot-space-2)); }
}
/* "Who is still to play" is the longer of the two: it shares the line from 290 px up. */
@media (max-width: 899px) {
  .ots-frame .otl-weekpage > .otl-match > .otl-preview-link[data-left] + .otl-seeboth { margin-top: clamp(-40px, (290 * var(--ot-u) - 100%) * 99, -1 * var(--ot-space-2)); }
}
@media (max-width: 520px) {
  .ots-frame .otl-weekpage > .otl-match > .otl-preview-link[data-left] + .otl-seeboth { margin-top: clamp(-32px, (290 * var(--ot-u) - 100%) * 99, -1 * var(--ot-space-2)); }
.ots-frame .otl-weekpage > .otl-match > .otl-preview-link[data-left] + .otl-seeboth { margin-right: calc(-1 * var(--ot-space-2)); }
}
@media (max-width: 379px) { .otl-match .otl-vs { display: none; } }
/* On the smallest phones, and with a wide system font, two jobs still show whole. */
@media (max-width: 520px) { .ots-card.otl-match .otl-note { margin: 0; } .ots-frame .otl-weekmain .otl-job { padding: var(--ot-space-1) 0; } }
@media (max-width: 379px) { .otl-mside-pts { font-size: var(--ot-text-display); } .ots-card .otl-odds-line strong { font-size: var(--ot-text-xl); } .otl-odds-line .otl-odds-more { font-size: var(--ot-text-xs); } }
@media (max-width: 379px) { .ots-frame .otl-weekmain .otl-job { column-gap: var(--ot-space-2); } .otl-weekmain .otl-job-right { min-width: 0; max-width: 92px; } .otl-weekmain .otl-job-by { font-size: var(--ot-text-sm); } }
@media (max-width: 359px) { .otl-match.otl-match[data-title]::before { width: clamp(0px, (100% - 116px - 150 * var(--ot-u)) * 999, 72px); height: 72px; } .ots-card.otl-match[data-title] .otl-odds-line { min-height: 84px; padding-right: clamp(0px, (100% - 84px - 150 * var(--ot-u)) * 999, 84px); } .ots-card.otl-match[data-title][data-stage="final"] .otl-odds-line strong { font-size: var(--ot-text-display); } }
@media (max-width: 379px) { .otl-mside-name { -webkit-line-clamp: 3; } }
@media (max-width: 339px) { .otl-mside-pts { font-size: var(--ot-text-title); } }
/* The bar is a field: a line every ten yards, brighter at midfield. */
.otl-chance { position: relative; display: flex; height: 16px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); overflow: hidden; }
.otl-chance::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, transparent calc(50% - 1px), var(--ot-surface) calc(50% - 1px), var(--ot-surface) calc(50% + 1px), transparent calc(50% + 1px)), repeating-linear-gradient(90deg, transparent 0, transparent calc(10% - 1px), color-mix(in srgb, var(--ot-surface) 55%, transparent) calc(10% - 1px), color-mix(in srgb, var(--ot-surface) 55%, transparent) 10%); }
.otl-chance > span { transition: width var(--ot-slow) ease-out, left var(--ot-slow) ease-out; }
.otl-chance-now { display: block; height: 100%; background: var(--ot-meter); }
.otl-chance-gain { display: block; height: 100%; background: var(--ot-good); box-shadow: inset 2px 0 0 var(--ot-meter-gap); }
/* How far it has moved today, flat, parted from the rest by a gap for eyes that can't tell the colors. */
.otl-chance-moved { position: absolute; top: 0; bottom: 0; box-sizing: border-box; border-inline: 2px solid var(--ot-surface); background: var(--ot-bad); }
.otl-chance-moved[data-up="true"] { background: var(--ot-good); }
.ots-card.otl-match > .otl-odds-line[data-moved] { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0 var(--ot-space-3); }
/* Who did it, at the left of how far it moved. */
.otl-odds-line[data-moved]:has(> .otl-scorer) > .otl-odds-said { flex: 1 0 100%; }
.otl-scorer { display: flex; flex: 0 1 auto; gap: var(--ot-space-1); min-width: 0; font-size: var(--ot-text-sm); white-space: nowrap; }
.otl-scorer-name { overflow: hidden; text-overflow: ellipsis; }
.otl-scorer > [data-up] { font-weight: 700; color: var(--ot-bad); }
.otl-scorer > [data-up="true"] { color: var(--ot-good); }
/* One piece wherever a line holds it (it takes a line of its own first); in twice the text on a narrow phone it breaks. */
.otl-moved { margin-left: auto; color: var(--ot-bad); font-size: var(--ot-text-sm); text-align: right; }
.otl-moved[data-up="true"] { color: var(--ot-good); }
.otl-scorer[data-held="true"], .otl-moved[data-held="true"] { visibility: hidden; }
/* The odds of the last visit, until the new ones are in. */
.otl-match[data-old] .otl-chance { filter: grayscale(1); opacity: 0.55; }
.ots-card.otl-match[data-old] .otl-odds-line strong, .otl-lineup[data-old] .otl-job-span { color: var(--ot-muted); }
@media (forced-colors: active) { .otl-chance { border: 1px solid CanvasText; } .otl-chance-now, .otl-chance-gain, .otl-chance-moved { forced-color-adjust: none; } .otl-crest { border-color: CanvasText; } }
/* On the matchup the bar is flat, with a mark at even odds. */
.otl-match .otl-chance { height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); box-shadow: inset 0 0 0 1px var(--ot-line); overflow: visible; }
.otl-match .otl-chance::after { inset: -3px 0; background: linear-gradient(90deg, transparent calc(50% - 1px), var(--ot-text-2) calc(50% - 1px), var(--ot-text-2) calc(50% + 1px), transparent calc(50% + 1px)); }
.otl-match .otl-chance[data-solo]::after { content: none; }
/* The chance through the day (ChanceLine.tsx): the line in the bar's colour, the even
   chance as a hairline behind it, the newest look as a dot. */
.otl-trail { margin-top: var(--ot-space-2); }
.otl-trail-line { display: block; width: 100%; height: 56px; overflow: visible; }
.otl-trail-words { margin: var(--ot-space-1) 0 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-trail-line path { fill: none; vector-effect: non-scaling-stroke; stroke-linecap: round; stroke-linejoin: round; }
.otl-trail-even { stroke: var(--ot-line); stroke-width: 1; }
.otl-trail-path { stroke: var(--ot-meter); stroke-width: 2; }
.otl-trail-away { stroke: var(--ot-meter); stroke-width: 2; stroke-dasharray: 0.1 6; opacity: 0.6; }
.otl-trail-now { stroke: var(--ot-meter); stroke-width: 8; }
.otl-trail-mark { stroke: var(--ot-muted); stroke-width: 1; }
.otl-trail-turn { stroke: var(--ot-accent-mark); stroke-width: 12; }
.otl-sundayrow { display: flex; justify-content: space-between; align-items: center; min-height: 44px; color: var(--ot-link); font-weight: 700; font-size: var(--ot-text-sm); text-decoration: none; }
.otl-kept > summary { display: flex; align-items: center; min-height: 44px; font-weight: 700; font-size: var(--ot-text-sm); cursor: pointer; }
.otl-match[data-old] .otl-trail-line { filter: grayscale(1); opacity: 0.55; }
@media (forced-colors: active) { .otl-trail-path, .otl-trail-now, .otl-trail-turn { stroke: CanvasText; } .otl-trail-even { stroke: GrayText; } }
.otl-match .otl-standing { margin: var(--ot-space-2) 0 0; color: var(--ot-text); font-weight: 600; }
.otl-match .otl-chance > :first-child { border-radius: var(--ot-radius-sm) 0 0 var(--ot-radius-sm); }
.ots-card .otl-odds-line strong { display: inline-block; margin-right: var(--ot-space-1); font-family: var(--ot-font-head); font-size: var(--ot-text-title); line-height: 1; color: var(--ot-accent-text); }
.otl-odds-more { display: block; color: var(--ot-good); font-size: var(--ot-text-base); font-weight: 650; }
.ots-card.otl-match[data-stage="final"] .otl-odds-line strong { font-size: var(--ot-text-display); }
.ots-card.otl-match:not([data-won="true"])[data-stage="final"] .otl-odds-line strong { color: var(--ot-text); }
.ots-card .otl-group { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 650; }
.ots-card.otl-match > .otl-left { margin: 0; line-height: 1.3; }
.otl-need { display: flex; align-items: center; gap: var(--ot-space-2); }
.ots-card.otl-match > .otl-need .otl-note { margin: 0; line-height: 1.3; }
.otl-jobs { list-style: none; margin: 0; padding: 0; }
.ots-card > .otl-note + .otl-jobs { margin-top: var(--ot-space-3); }
.otl-jobs li + li { border-top: 1px solid var(--ot-line); }
/* The other of two defenses for one spot: under the change it belongs to, not one more. */
.otl-jobs > li[data-instead] { margin-left: var(--ot-space-4); padding-left: var(--ot-space-3); border-top: 0; border-left: 2px solid var(--ot-line-strong); }
${FIX_CSS}.ots-frame .otl-job { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: 6px var(--ot-space-3); width: 100%; min-height: 60px; padding: 10px 0; box-sizing: border-box; border: 0; background: transparent; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.ots-frame .otl-job-go { position: absolute; z-index: 1; inset: 0 -8px; width: auto; min-height: 0; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; }
.otl-jobs > li:first-child .otl-job-go { top: -6px; }
.ots-frame .otl-job:has(> .otl-job-go:hover) .otl-job-title { text-decoration: underline; text-underline-offset: 3px; }
.otl-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px var(--ot-space-3); min-height: 60px; box-sizing: border-box; }
.otl-advice { padding: var(--ot-space-3) 0; }
.otl-jobs > li:first-child, .otl-jobs > li:first-child > .otl-job { padding-top: 0; }
.otl-jobs:last-child > li:last-child { padding-bottom: 0; }
.otl-job-main { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-2) var(--ot-space-4); flex: 1 1 0; min-width: 0; align-items: center; }
.otl-half { display: flex; align-items: center; min-width: 0; }
.otl-half-words { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otl-half .op-lead { flex: none; }
/* A finger opens the player from his whole half, so neither half is too thin to hit. */
@media (pointer: coarse) { .otl-half.ot-taps { min-height: 40px; } }
.otl-nobody { display: block; box-sizing: border-box; width: 40px; height: 40px; border-radius: 50%; border: 2px dashed var(--ot-line-strong); }
.otl-job-title { font-weight: 700; line-height: 1.25; overflow-wrap: anywhere; }
/* The other half of the move ("Sit Colt Reyes"): read with the title, lighter than it. */
.otl-job-detail { color: var(--ot-text-2); font-size: var(--ot-text-base); font-weight: 500; line-height: 1.25; overflow-wrap: anywhere; }
/* Why a move is suggested and what it gains is a sentence: the body size. The span of weeks
 * and "vs" are captions. */
.otl-job-by, .otl-job-span, .otl-vs { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-job-by { font-size: var(--ot-text-base); line-height: 1.35; overflow-wrap: anywhere; }
.otl-half-out > .otl-half-words:first-child { padding-left: 50px; }
/* Narrow: the second player under the first, smaller. With room: side by side. The box the
   rows sit in decides, so a side column on a computer stacks as a phone does. */
.otl-half-out .op-pic { --d: 28px; margin: 0 6px; filter: saturate(.35); opacity: .8; }
.otl-half-out .op-logo { display: none; }
.otl-half-out .otl-half-words { flex-direction: row; flex-wrap: wrap; align-items: center; gap: 0 7px; }
.otl-job-tags { box-sizing: border-box; flex: 1 0 100%; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1); padding-left: 50px; }
.otl-tag { display: inline-block; padding: 1px 7px; border: 0; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-xs); font-weight: 600; line-height: 1.5; white-space: nowrap; }
.otl-job-tags .otl-tag { white-space: normal; }
.ots-frame .otl-job .otl-tag-tap { position: relative; z-index: 2; }
.otl-tag-tap { display: flex; margin: -12px 0; padding: 12px 0; border: 0; background: none; font: inherit; cursor: pointer; }
.otl-job-bys { box-sizing: border-box; flex: 1 0 100%; display: flex; flex-direction: column; gap: 2px; padding-left: 50px; }
.otl-jobs { container-type: inline-size; }
/* In em too: with large text two columns would run into the points. */
@container (min-width: 480px) and (min-width: 24em) {
  .otl-job-main[data-two="true"] { grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); }
  .otl-half-out > .otl-half-words:first-child { padding-left: 0; }
  .otl-half-out .op-pic { --d: 40px; margin: 0; }
  .otl-half-out .op-logo { display: flex; }
  .otl-half-out .otl-half-words { flex-direction: column; flex-wrap: nowrap; align-items: flex-start; gap: 2px; }
}
.otl-job-right { display: flex; flex-direction: column; align-items: flex-end; flex: none; min-width: 76px; max-width: 116px; text-align: right; }
/* Large text: his name takes the whole line, what it is worth stands under it. */
@container (max-width: 14em) {
  .ots-frame .ots-card .otl-job-main { flex-basis: 100%; }
  .ots-frame .ots-card .otl-job-right { flex: 1 1 auto; flex-flow: row wrap; align-items: baseline; justify-content: flex-end; gap: 0 var(--ot-space-2); max-width: none; }
}
.otl-job-pts { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.15; font-weight: 700; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-starters { position: relative; display: flex; flex-direction: column; gap: var(--ot-space-2); min-width: 0; }
.otl-starters p { margin: 0; }
.ots-frame .otl-starters-go { position: absolute; z-index: 1; inset: 0; width: 100%; min-height: 0; padding: 0; border: 0; border-radius: var(--ot-radius-lg); background: none; cursor: pointer; }
.otl-starters-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.otl-starters-head h2 { margin: 0; }
.otl-starters-head .ots-icon { flex: none; color: var(--ot-muted); }
.ots-frame .otl-starters:has(> .otl-starters-go:hover) h2 { text-decoration: underline; text-underline-offset: 3px; }
/* One row on a phone: nine of them, 36 px each, in the 326 px a card leaves; more wrap. */
.otl-faces { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; }
.otl-faces li { display: flex; align-items: center; justify-content: center; width: 36px; height: 44px; }
.otl-faces .op-pic, .otl-faces .otl-nobody { --d: 32px; }
.otl-faces .op-logo { right: -3px; bottom: -2px; width: 14px; height: 14px; }
.otl-faces .otl-nobody { width: var(--d); height: var(--d); }
.ots-frame .otl-faces .ot-tap { margin: 0; padding: 6px 2px; }
.otl-faces li[data-change="true"] .op-pic { border-radius: 50%; outline: 2px solid var(--ot-accent-mark); outline-offset: 2px; }
.otl-faces li[data-change="true"] .otl-nobody { border-color: var(--ot-accent-mark); }
.ots-card .otl-starters-line { font-weight: 650; font-variant-numeric: tabular-nums; }
${CALM_CSS}
.otl-underfoot > .otl-foot { margin: 0; padding-inline: var(--ot-space-4); }
/* A small phone during games: the first row of points stays above the bottom bar. */
@media (max-width: 520px) { .otl-starters[data-scores="true"] { gap: var(--ot-space-1); padding-top: var(--ot-space-2); } .otl-starters[data-scores="true"] .otl-face-pts { line-height: 1; } }
/* Game day: rows of five, each with his points under him. */
.otl-starters[data-scores="true"] .otl-faces { display: grid; grid-template-columns: repeat(auto-fill, minmax(max(20%, 3.4 * var(--ot-text-sm)), 1fr)); row-gap: var(--ot-space-2); }
.otl-starters[data-scores="true"] .otl-faces li { flex-direction: column; justify-content: flex-start; width: auto; height: auto; }
.otl-starters[data-scores="true"] .op-pic, .otl-starters[data-scores="true"] .otl-nobody { --d: 38px; }
/* The words stand in the middle under his face, clear of the ring around a change. */
.otl-starters[data-scores="true"] .op-lead { margin: 0 0 2px; }
.otl-face-name { width: 100%; padding: 0 2px; box-sizing: border-box; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; text-align: center; color: var(--ot-text-2); font-size: var(--ot-text-sm); line-height: 1.2; }
.otl-starters[data-scores="true"] .op-logo { right: -4px; width: 18px; height: 18px; }
.otl-face-score { display: flex; flex-direction: column; align-items: center; max-width: 100%; text-align: center; line-height: 1.2; }
.otl-face-pts { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-face-pts[data-scored="false"] { color: var(--ot-muted); }
.otl-face-when { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-face-when[data-live="true"] { color: var(--ot-good); }
/* With two columns the starters are named rows (#2952), and each column is as tall as what it
   holds. */
.otl-named { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
:is(#app, .ots-frame) .otl-named li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 42px; margin: 0; padding: 0; border-top: 1px solid var(--ot-line); }
:is(#app, .ots-frame) .otl-named li:first-child { border-top: 0; }
.ots-frame .otl-starters .otl-named .op-pic, .ots-frame .otl-starters .otl-named .otl-nobody { --d: 32px; width: var(--d); height: var(--d); }
.otl-named .op-logo { right: -3px; bottom: -2px; width: 14px; height: 14px; }
:is(#app, .ots-frame) .otl-named .ot-tap { margin: -4px; padding: 4px; }
.otl-named li[data-change="true"] .op-pic { border-radius: 50%; outline: 2px solid var(--ot-accent-mark); outline-offset: 2px; }
.otl-named li[data-change="true"] .otl-nobody { border-color: var(--ot-accent-mark); }
.otl-named-words { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.25; }
.otl-named-words strong { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.otl-named .otl-named-words .ot-tapname { position: relative; z-index: 2; padding: 0; text-decoration: none; }
@media (hover: hover) { .otl-named .otl-named-words .ot-tapname:hover { text-decoration: underline; } }
.otl-named-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-named-meta .otl-face-when { margin-left: var(--ot-space-1); }
.otl-foot { display: flex; flex-direction: column; gap: var(--ot-space-2); margin-top: var(--ot-space-2); }
.otl-foot:empty { display: none; }
.ots-card .otl-foot > p { margin: 0; }
.ots-card .otl-week-nothing { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-gone { display: flex; flex-direction: column; gap: var(--ot-space-3); align-items: flex-start; }
.ots-card .otl-gone-place { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; }
.otl-gone .otl-group { margin: 0; }
.ots-card .otl-gone-teams { list-style: none; margin: 0; padding: 0; width: 100%; display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--ot-space-2) var(--ot-space-4); }
.otl-gone-teams li { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; overflow-wrap: anywhere; }
.otl-shapes { animation: otl-appear .15s .2s both; }
.otl-shapes i { animation: otl-shapes 1.6s ease-in-out infinite; display: block; background: var(--ot-waiting); border-radius: var(--ot-radius-sm); }
.otl-shapes .otl-shape-face { flex: none; width: 40px; height: 40px; border-radius: 50%; }
.otl-match.otl-shapes .otl-shape-face { width: 64px; height: 64px; }
.otl-shape-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 64px; }
.otl-shape-words { flex: 0 1 220px; height: 14px; }
.otl-shape-num { width: 72px; height: 28px; }
.otl-shape-row .otl-shape-num { width: 56px; height: 18px; margin-left: auto; }
.otl-shapes .otl-shape-bar { height: 16px; }
.otl-week .otl-shapes + .ots-status { padding: var(--ot-space-3) 0; }
@keyframes otl-appear { from { opacity: 0; } }
.ots-frame .otl-lastweek { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); width: 100%; min-height: 44px; padding: var(--ot-space-2) var(--ot-space-4); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: inherit; font: inherit; font-weight: 700; text-align: left; white-space: normal; overflow-wrap: anywhere; cursor: pointer; }
.otl-lastweek > .ots-icon { flex: none; color: var(--ot-muted); }
.ots-frame .otl-lastweek[data-wait] { box-sizing: border-box; cursor: default; }
.otl-lastweek[data-wait] > span { color: transparent; border-radius: var(--ot-radius-sm); background: var(--ot-waiting); }
.otl-lastweek[data-wait] > .ots-icon { visibility: hidden; }
.otl-lastweek[data-late="true"] > * { animation: otl-appear .2s; }
@media (prefers-reduced-motion: reduce) { .otl-lastweek[data-late="true"] > * { animation: none; } }
@keyframes otl-shapes { 0%, 100% { opacity: .6; } 50% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .otl-shapes i { animation: none; } }
.otl-weekpage > .otl-keep { grid-column: 1 / -1; padding-block: var(--ot-space-2); padding-right: var(--ot-space-1); }
.otl-keep-row { position: relative; display: flex; align-items: center; gap: var(--ot-space-2); }
.otl-keep-row > * { flex: none; }
.otl-keep-mark { display: inline-flex; padding: var(--ot-space-1); border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.otl-keep-row > .otl-keep-words { flex: 1 1 0; min-width: 0; }
.otl-weekpage .otl-keep .otl-keep-words > * { margin: 0; font-family: inherit; font-size: var(--ot-text-base); line-height: 1.3; }
.otl-weekpage .otl-keep .otl-keep-words > .otl-note { font-size: var(--ot-text-base); }
.ots-frame .otl-keep-open { min-height: 0; margin: -10px 0 -12px; padding: 10px 0 12px; border: 0; background: none; color: inherit; font: inherit; text-align: left; white-space: normal; cursor: pointer; }
@media (max-width: 339px) { .ots-frame .otl-keep-open { margin: -6px 0; padding: 6px 0; } }
/* The whole row opens the steps; the x stays above it. */
.otl-keep-open::after { content: ""; position: absolute; inset: calc(-1 * var(--ot-space-2)) 0; }
.otl-keep-row > .ots-icon { color: var(--ot-muted); transition: transform var(--ot-fast) ease-out; }
.otl-keep-row:has([aria-expanded="true"]) > .ots-icon { transform: rotate(90deg); }
.ots-frame .otl-keep-x { position: relative; z-index: 1; margin-left: calc(-1 * var(--ot-space-2)); display: inline-flex; align-items: center; justify-content: center; width: 44px; min-width: 44px; height: 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; color: var(--ot-muted); cursor: pointer; }
.otl-keep-steps { padding: var(--ot-space-2) var(--ot-space-3) var(--ot-space-2) 0; }
.otl-keep-steps p { margin: var(--ot-space-2) 0; }
.otl-keep-steps a { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); }
@media ${WIDE_FROM} {
  /* Not the phone's card pulled wide (#1833): the two scores stand together at the left, as
     close as on a phone, and the chance is the card's second figure at the right, with its
     bar under it. */
  .otl-match.otl-match { display: grid; grid-template-columns: fit-content(62%) minmax(0, 1fr); column-gap: var(--ot-space-8); align-items: center; }
  .otl-match > * { grid-column: 1 / -1; }
  .otl-match > .otl-msides { grid-area: 2 / 1 / span 2; flex-wrap: nowrap; gap: var(--ot-space-6); }
  .otl-match > .otl-msides > .otl-mside { flex: 0 1 auto; }
  .otl-match > .otl-chance { grid-area: 3 / 2; align-self: start; }
  /* Under the scores, in their column. */
  .otl-match > .otl-near { grid-column: 1; width: 0; min-width: 100%; }
  .otl-match > .otl-odds-line { grid-area: 2 / 2; align-self: end; line-height: 1.4; }
  .otl-match > .otl-left { grid-area: 4 / 2; }
  /* The day's line sits under the bar, and what follows the bar moves down a row. */
  .otl-match > .otl-trail { grid-area: 4 / 2; margin-top: 0; }
  .otl-match:has(> .otl-trail) > .otl-left, .ots-frame .otl-match:has(> .otl-trail) > .otl-seeboth { grid-row: 5; }
  .otl-match:has(> .otl-trail) > .otl-msides { grid-row-end: span 3; }
  /* No opponent, so no bar: the line belongs under your score. */
  .otl-match:not(:has([data-you="false"])) > .otl-left { grid-area: 4 / 1; }
  .otl-mside-pts { font-size: min(var(--ot-text-giant), max(96px, 8.5vw)); }
  .otl-crest { width: 44px; height: 44px; font-size: var(--ot-text-md); }
  .otl-mside-name { font-size: var(--ot-text-md); }
  .ots-card.otl-match > .otl-odds-line strong { display: block; margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-big); }
  .ots-card.otl-match[data-stage="final"] > .otl-odds-line strong { font-size: var(--ot-text-big); }
  .otl-match:has(> .otl-seeboth) > .otl-odds-line:not(:has(~ .otl-left)) { grid-row-end: auto; }
  .otl-match:has(> .otl-seeboth) > .otl-left { padding-right: max(0px, 11.4 * var(--ot-text-sm) - var(--ot-large)); padding-bottom: min(var(--ot-control), var(--ot-large)); }
  .otl-match .otl-moved { margin-left: 0; }
  .ots-frame .otl-match > .otl-seeboth { grid-area: 4 / 2; justify-self: end; margin: min(var(--ot-control), var(--ot-large)) 0 0; }
  /* The other lines stand under the scores, beside the link, not across a row of their own
     below it. Their width is left out of the column's, so a long one doesn't squeeze the bar. */
  .ots-card.otl-match > .otl-note:not(.otl-left) { grid-column: 1; width: 0; min-width: 100%; margin: 0; align-self: end; }
  .ots-frame .otl-match > .otl-preview-link { grid-column: 1; justify-self: start; margin: 0 0 -8px; }
  /* The two links share the card's last row: the second takes the first free place beside the
     first, and the first starts below what stands under the bar (who is left, the day's line). */
  .ots-frame .otl-match > .otl-preview-link + .otl-seeboth { grid-area: auto / 2; align-self: center; margin: 0 0 -8px; }
  .ots-frame .otl-match:has(> :is(.otl-left, .otl-trail)):not(:has(> :is(.otl-near, .otl-note:not(.otl-left)))) > .otl-preview-link { grid-row: 5; }
  .ots-frame .otl-match:has(> .otl-left):has(> .otl-trail) > .otl-preview-link.otl-preview-link { grid-row: 6; }
}
/* A move in one column: his face, then who, when, and who makes way under one another. */
.otl-brief { display: grid; flex: 1 1 0; grid-template-columns: auto minmax(0, 1fr); align-items: start; min-width: 0; line-height: 1.3; }
.otl-brief > * { grid-column: 2; }
.otl-brief > :first-child { grid-area: 1 / 1 / span 5; }
.otl-brief-top { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: var(--ot-space-2); min-width: 0; }
.otl-brief-top > .otl-job-right { margin-left: auto; }
/* With large text the worth goes under the name, which then has the whole line. */
.otl-brief-words { flex: 1 1 calc(88 * var(--ot-u)); display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.otl-brief-facts { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-brief-fact { display: inline-block; }
.otl-brief-facts .op-pos { margin-right: 3px; }
.otl-brief .otl-job-pts { line-height: 1; }
/* Lineup in one column: the matchup in less height, This week being the page about the score. */
.otl-match[data-small="true"] .otl-msides { gap: var(--ot-space-4); }
.otl-match[data-small="true"] .otl-mside { gap: 0 var(--ot-space-2); }
.otl-match[data-small="true"] .otl-crest { grid-row: 1 / span 2; width: 40px; height: 40px; }
.otl-match[data-small="true"] .otl-mside:last-child:not(:first-child) .otl-crest { grid-area: 1 / 2 / span 2; }
.otl-match[data-small="true"] .otl-mside > [data-team] { grid-row: 1 / span 2; }
.otl-match[data-small="true"] .otl-mside:last-child:not(:first-child) > [data-team] { grid-area: 1 / 2 / span 2; }
.otl-match[data-small="true"] .otl-mside-name { font-size: var(--ot-text-sm); }
.otl-match[data-small="true"] .otl-mside-pts { grid-column: 2; font-size: var(--ot-text-title); line-height: 1; }
.otl-match[data-small="true"] .otl-mside:last-child:not(:first-child) .otl-mside-pts { grid-column: 1; }
.otl-match[data-small="true"][data-stage="before"] .otl-mside-under { display: none; }
:is(.otl-match[data-small="true"], .otl-match[data-title]) .otl-vs { display: none; }
.ots-card.otl-match[data-small="true"] .otl-odds-line strong { font-size: var(--ot-text-lg); }
/* Around the league on a phone: score cards in a row, two in view and a part of the third. */
.otl-otherscores { min-width: 0; }
.otl-scoresbar { margin-bottom: var(--ot-space-1); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 var(--ot-space-3); }
.otl-scoresbar > h2 { margin: 0; }
.ots-frame .otl-allscores { min-height: 44px; margin: -10px 0; padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ots-card .otl-strip { list-style: none; display: flex; gap: var(--ot-space-2); margin: 0 calc(-1 * var(--ot-space-4)); padding: var(--ot-space-1) var(--ot-space-4); overflow-x: auto; scroll-snap-type: x proximity; scroll-padding-inline: var(--ot-space-4); overscroll-behavior-x: contain; }
.otl-strip > li { display: flex; flex: 0 0 min(calc(176 * var(--ot-u)), max(calc(144 * var(--ot-u)), 50% - 20px), 100% - 24px); min-width: 0; scroll-snap-align: start; }
.ots-frame .otl-tile { flex: 1; min-width: 0; min-height: 44px; display: flex; flex-direction: column; gap: var(--ot-space-1); padding: var(--ot-space-2); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-raised); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otl-tile-side { display: flex; align-items: center; gap: 6px; min-height: 32px; }
.otl-tile .ots-team { --d: 22px; }
.otl-tile-place { flex: none; min-width: 1.2em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-tile-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; flex: 1; min-width: 0; overflow: hidden; overflow-wrap: anywhere; line-height: 1.2; }
.otl-tile-pts { flex: none; font-family: var(--ot-font-head); font-size: var(--ot-text-md); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-tile-side[data-behind="true"] :is(.otl-tile-name, .otl-tile-pts) { color: var(--ot-muted); }
.otl-tile-side[data-won="true"] .otl-tile-name { font-weight: 600; }
.otl-tile-side[data-odds="true"] { position: relative; padding-bottom: 6px; }
.otl-tile-side[data-odds="true"]::before { content: ""; position: absolute; left: 28px; right: 0; bottom: 0; height: 3px; border-radius: var(--ot-radius-sm); background: linear-gradient(to right, var(--ot-accent-mark) calc(var(--p) * 100%), var(--ot-line) 0); }
.otl-tile-side[data-odds="true"][data-behind="true"]::before { background: linear-gradient(to right, var(--ot-muted) calc(var(--p) * 100%), var(--ot-line) 0); }
.otl-tile-under { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;
