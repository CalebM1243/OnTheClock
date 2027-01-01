/** The start page (choosing a league), the ESPN steps, and the page before a draft. */
import { CALENDAR_CSS } from "../site/calendar.styles";
import { WAYS_CSS } from "./starts.styles";
import { TEAM_DISC_CSS } from "../site/TeamDisc";

export const START_CSS = `${TEAM_DISC_CSS}${CALENDAR_CSS}
.otl-start, .otl-predraft { display: grid; gap: var(--ot-space-3); min-width: 0; align-items: start; }
.otl-start > *, .otl-predraft > * { min-width: 0; }
.otl-start h2, .otl-predraft h2 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-start h2:focus { outline: none; }
.otl-start .otl-chooser { gap: var(--ot-space-4); }
.otl-whostart a { display: inline-flex; align-items: center; min-height: 44px; }
/* The two sites: one card each, saying what it takes. The chosen one wears the amber ring. */
.otl-sites { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 7em), 1fr)); gap: var(--ot-space-3); }
.ots-frame .otl-sites button { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; min-height: 76px; padding: var(--ot-space-3) var(--ot-space-4); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-btn); color: var(--ot-text); text-align: left; white-space: normal; box-shadow: inset 0 0 0 1px var(--ot-line-strong); transition: box-shadow 120ms, background-color 120ms; }
.otl-sites strong { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; font-weight: 700; }
.otl-sites span { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.35; }
.ots-frame .otl-sites button:hover:not([aria-pressed="true"]) { box-shadow: inset 0 0 0 1px var(--ot-muted); }
.ots-frame .otl-sites button[aria-pressed="true"] { background: var(--ot-accent-bg); box-shadow: inset 0 0 0 2px var(--ot-accent-mark); }
.otl-sites button[aria-pressed="true"] span { color: var(--ot-text-2); }
@media (forced-colors: active) { .ots-frame .otl-sites button { border: 1px solid ButtonBorder; } .ots-frame .otl-sites button[aria-pressed="true"] { border: 3px solid Highlight; } }
.otl-start .otl-find { grid-template-columns: 1fr; max-width: 420px; }
.otl-start .otl-paste { margin-top: calc(-1 * var(--ot-space-2)); }
.otl-user { display: flex; flex-direction: column; gap: var(--ot-space-1); min-width: 0; }
.otl-start .otl-find label { font-weight: 600; color: var(--ot-text); }
.otl-start .otl-find small { color: var(--ot-muted); font-weight: 400; font-size: var(--ot-text-sm); }
.otl-start .otl-find input, .otl-start .otl-find .ot-btn { min-height: 48px; }
.otl-start .otl-find .ot-btn { font-size: var(--ot-text-base); }
.otl-found { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); margin: 0; color: var(--ot-text-2); }
.ots-card .otl-start-none { margin: var(--ot-space-3) 0 calc(-1 * var(--ot-space-2)); padding-top: var(--ot-space-2); border-top: 1px solid var(--ot-line); color: var(--ot-muted); font-size: var(--ot-text-base); }
.otl-start-none a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.otl-needs-chrome > * { margin: 0; } .otl-needs-chrome { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-3); }
.otl-needs-chrome .ot-btn { min-height: 48px; font-size: var(--ot-text-base); }
.otl-start .otl-where p { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otl-start-none p { margin: 0; } .otl-start-none .otl-start-without { display: flex; flex-wrap: wrap; column-gap: var(--ot-space-5); }
.otl-start .otl-where { margin-top: calc(-1 * var(--ot-space-3)); }
.otl-start .otd-setup { margin: 0; padding: 0; max-width: none; }
.otl-gives { padding: var(--ot-space-3) var(--ot-space-4); }
.otl-gives h2 { margin: 0 0 var(--ot-space-3); }
.otl-gives ul, .otl-around ul { list-style: none; margin: 0; padding: 0; }
.otl-gives ul { display: grid; gap: var(--ot-space-4); }
.otl-gives li { display: flex; align-items: center; gap: var(--ot-space-3); }
.otl-give-icon { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 40px; height: 40px; border-radius: 50%; background: var(--ot-tile); box-shadow: inset 0 0 0 1px var(--ot-tile-edge); color: var(--ot-text-2); }
.otl-give-words { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 2px; color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.4; }
.otl-give-words strong, .otl-give-words a { color: var(--ot-text); font-size: var(--ot-text-base); font-weight: 650; line-height: 1.3; }

/* ESPN: numbered steps. */
.otl-espn { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otl-espn > * { margin: 0; }
.otl-espn h3 { font-size: var(--ot-text-base); font-weight: 650; }
.otl-start-say { font-size: var(--ot-text-base); }
.otl-espn > .ot-btn, .otl-set-steps .ot-btn { min-height: 48px; font-size: var(--ot-text-base); }
.otl-start-said:empty { display: none; }
.otl-start-said { color: var(--ot-text-2); font-size: var(--ot-text-base); overflow-wrap: anywhere; }
.otl-set-steps { list-style: none; counter-reset: step; padding: 0; display: grid; gap: var(--ot-space-4); }
.otl-set-steps li { counter-increment: step; position: relative; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding-left: 44px; min-height: 32px; }
.otl-set-steps li::before { content: counter(step); position: absolute; left: 0; top: 0; display: flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 50%; background: var(--ot-raised); color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-md); font-weight: 700; }
.otl-set-steps li:not(:last-child)::after { content: ""; position: absolute; left: 15px; top: 36px; bottom: calc(-1 * var(--ot-space-4) + 4px); width: 2px; background: var(--ot-line); }
.otl-set-steps span { color: var(--ot-muted); font-size: var(--ot-text-base); }
.otl-set-steps .ot-btn { margin-top: var(--ot-space-2); }
.otl-espn-look { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-3); padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); color: var(--ot-muted); font-size: var(--ot-text-base); }
.otl-espn-look span { flex: 1 1 160px; }

/* Before the draft. */
/* The countdown is this page's headline moment: larger, in the same amber light as the matchup. */
.otl-draft-lead.otl-draft-lead { background: radial-gradient(85% 120% at 0 0, color-mix(in srgb, var(--ot-accent) 18%, transparent), transparent 62%), linear-gradient(var(--ot-lead-top), var(--ot-surface)); }
.otl-draft-lead h2 { font-size: min(var(--ot-text-big), 21vw); line-height: 0.95; text-wrap: balance; margin: 0 0 var(--ot-space-2); }
@media (min-width: 900px) { .otl-draft-lead h2 { font-size: var(--ot-text-giant); } }
.ots-card .otl-draft-date { margin: 0 0 var(--ot-space-4); color: var(--ot-text-2); }
.otl-spot { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-4) 0; border-top: 1px solid var(--ot-line); }
.otl-spot .ots-team { margin: 4px; }
/* Large text: the pick goes under the team, which keeps the row. */
.otl-spot > .otl-team-words { flex-basis: min(60%, var(--ot-large)); }
.otl-spot-name { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; overflow-wrap: anywhere; }
.otl-spot-pick { flex: none; display: flex; flex-direction: column; align-items: flex-end; text-align: right; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-spot-pick strong { color: var(--ot-accent-text); font-family: var(--ot-font-head); font-size: var(--ot-text-display); line-height: 1; }
.otl-draft-lead .otl-draft-links { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); }
.otl-draft-lead .otl-draft-links .ot-btn { flex: 1 1 200px; min-width: 0; white-space: normal; min-height: 48px; font-size: var(--ot-text-base); }
@media (min-width: 700px) and (max-width: 899px) { .otl-draft-lead .otl-draft-links .ot-btn { max-width: 440px; } }
.otl-draft-lead .otl-draft-links .ots-asked { flex-basis: 100%; margin: var(--ot-space-2) 0 0; text-align: center; }
.otl-draft-row { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); min-height: var(--ot-control); color: inherit; text-decoration: none; }
.otl-draft-lead .otl-draft-row h2 { margin: 0; font-size: var(--ot-text-title); line-height: 1.15; }
.otl-draft-row > svg { flex: none; width: var(--ot-space-5); height: var(--ot-space-5); }
.otl-before ul, .otl-roundone ol { margin: 0; padding: 0; list-style: none; }
.otl-before a { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); min-height: var(--ot-control); color: inherit; text-decoration: none; }
.otl-roundone li { display: flex; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; overflow-wrap: anywhere; }
.otl-roundone li[data-you] { font-weight: 700; }
.otl-draft-lead .otl-draft-links + p { margin: var(--ot-space-3) 0 0; }
.otl-around li { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); min-height: 60px; }
@media (max-width: 899px) { .otl-around li:nth-child(n + 5) { display: none; } }
.otl-around h3 { margin: var(--ot-space-3) 0 0; font-size: var(--ot-text-sm); }
.ots-frame .otl-rounds { display: flex; flex-wrap: nowrap; overflow-x: auto; max-width: 100%; }
.otl-rounds button { flex: none; }
.ots-frame .otl-rounds button[aria-selected="true"] { background: var(--ot-text); color: var(--ot-bg); }
@media (forced-colors: active) { .ots-frame .otl-rounds button[aria-selected="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.otl-panels { display: grid; grid-template-columns: minmax(0, 1fr); }
.otl-panels > div { grid-area: 1 / 1; min-width: 0; }
.otl-panels > [data-off] { visibility: hidden; }
.otl-panels[data-fit] > [data-off] { display: none; }
.otl-tagged { flex: none; margin-left: auto; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-around li + li { border-top: 1px solid var(--ot-line); }
.otl-around-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--ot-space-3); }
.otl-around-head span { flex: none; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-usual { flex: none; color: var(--ot-muted); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 600; font-variant-numeric: tabular-nums; }
.otl-around-all { display: flex; align-items: center; justify-content: space-between; min-height: var(--ot-control); margin: var(--ot-space-1) 0 calc(-1 * var(--ot-space-2)); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; }
.otl-around .ots-skel i { height: 52px; background: var(--ot-waiting); }
.otl-first { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-first h2 { margin: 0; }
.otl-first p { margin: 0; }
.otl-first > .ot-btn { align-self: flex-start; }
.otl-first progress { width: 100%; accent-color: var(--ot-accent-mark); }
/* The Draft page puts a label over its field, in a column: here they share a line. */
.otl-first .otl-first-spot { display: flex; flex-flow: row wrap; align-items: center; gap: var(--ot-space-2); }
.otl-first-spot select { min-height: 44px; }
.otl-first ol, .otl-first ul { list-style: none; margin: 0; padding: 0; }
.otl-first ol { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: var(--ot-space-3) var(--ot-space-4); margin-top: var(--ot-space-2); }
.otl-first h3 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-sm); }
.otl-first ul { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--ot-space-2); }
.otl-first ul li { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); min-width: 0; }
:is(#app, .ots-frame) .otl-first-pick { display: flex; flex: 1; flex-direction: column; align-items: center; align-self: stretch; min-width: 0; min-height: 44px; margin: 0; padding: var(--ot-space-1) var(--ot-space-2); border: 1px solid transparent; border-radius: var(--ot-radius-md); background: none; color: inherit; font: inherit; font-size: var(--ot-text-sm); text-align: center; overflow-wrap: anywhere; cursor: pointer; }
:is(#app, .ots-frame) .otl-first-pick[aria-pressed="true"] { border-color: var(--ot-text); background: var(--ot-inset); font-weight: 650; }
.otl-first-times { color: var(--ot-muted); }
${WAYS_CSS}/* The whole row is the link. */
@media (min-width: 900px) {
  .otl-start { grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--ot-space-6); }
  .otl-start .otl-start-card { padding: var(--ot-space-6); }
  .otl-gives { padding: var(--ot-space-6) 0 0; }
  .otl-predraft { gap: var(--ot-space-4); }
  .otl-predraft[data-cols] { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .otl-predraft[data-cols] > .otl-around { grid-row: 1 / span 2; grid-column: 2; }
  .otl-predraft[data-cols] > .otl-first { grid-column: 1 / -1; }
  .otl-predraft[data-cols] > .otd-left, .otl-predraft[data-cols] > .otl-draft-lead { grid-column: 1; }
  /* With no draft order yet there are no neighbours to show: what is left to do stands there. */
  .otl-predraft[data-cols]:not(:has(> .otl-around)) > .otd-left { grid-column: 2; }
}
@media (prefers-reduced-motion: reduce) { .ots-frame .otl-sites button { transition: none; } }
`;
