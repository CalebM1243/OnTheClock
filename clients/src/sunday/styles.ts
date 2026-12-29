/** Sunday on the TV. On a wide screen the stage is 720 px tall and grown to fit, so the
 * smallest text (17 px) is 2.4% of the height. */
export const SUNDAY_CSS = `
.osu-wide { position: fixed; inset: 0; overflow: hidden; background: var(--ot-bg); color: var(--ot-text); }
.osu-wide .osu-stage { position: absolute; top: 0; left: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); box-sizing: border-box; padding: var(--ot-space-4) var(--ot-space-5); transform-origin: top left; }
.osu-wide[data-idle] { cursor: none; }
.osu-narrow .osu-stage { display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-4); }
.osu-top { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-4); min-height: var(--ot-control); }
.osu-top h1 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-title); line-height: 1.1; }
.osu-clock { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-title); font-variant-numeric: tabular-nums; color: var(--ot-muted); }
.osu-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin-left: auto; }
.osu-buttons[hidden] { display: none; }
.osu-wide .osu-buttons > * { font-size: var(--ot-text-md); }
.osu-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-md); }
.osu-grid { margin: 0; padding: 0; list-style: none; display: grid; gap: var(--ot-space-3); }
.osu-wide .osu-grid { flex: 1 1 0; min-height: 0; grid-template-columns: repeat(var(--columns), minmax(0, 1fr)); grid-auto-rows: minmax(0, 1fr); }
.osu-card { display: flex; flex-direction: column; justify-content: center; gap: var(--ot-space-2); min-width: 0; padding: var(--ot-space-3) var(--ot-space-4); border-radius: var(--ot-radius-lg); background: var(--ot-surface); }
.osu-wide .osu-lead { grid-column: 1 / -1; border: 2px solid var(--ot-accent-mark); }
.osu-side { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.osu-team { display: flex; flex-direction: column; flex: 1 1 0; min-width: 0; margin: 0; line-height: 1.15; }
.osu-you { font-size: var(--ot-text-sm); font-weight: 700; color: var(--ot-accent-text); }
.osu-name { overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; font-size: var(--ot-text-md); font-weight: 600; }
.osu-left { color: var(--ot-muted); font-size: var(--ot-text-md); }
.osu-goal { display: inline-block; max-width: 100%; overflow: hidden; vertical-align: bottom; white-space: nowrap; text-overflow: ellipsis; color: var(--ot-accent-text); font-weight: 700; }
.osu-goal::before { content: "\\25CF  " / ""; }
.osu-points { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-display); font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.osu-wide .osu-lead .osu-name { font-size: var(--ot-text-title); }
.osu-wide .osu-lead .osu-points { font-size: var(--ot-text-big); }
.osu-wide .osu-lead .ots-team { --d: 64px; }
.osu-chance { display: flex; align-items: center; gap: var(--ot-space-3); font-size: var(--ot-text-md); font-variant-numeric: tabular-nums; }
.osu-bar { flex: 1; height: 8px; border-radius: var(--ot-radius-pill); overflow: hidden; background: var(--ot-axis); }
.osu-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.osu-need { margin: 0; font-size: var(--ot-text-md); font-weight: 600; text-wrap: balance; }
.osu-foot { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-5); font-size: var(--ot-text-md); color: var(--ot-muted); }
.osu-foot p { margin: 0; }
.osu-foot .osu-best { color: var(--ot-text); font-size: var(--ot-text-lg); font-weight: 600; }
/* A phone with large text: the points take a line of their own and the name keeps its width. */
.osu-narrow .osu-side { flex-wrap: wrap; }
.osu-narrow .osu-team { flex-basis: 6em; }
.osu-narrow .osu-points { margin-left: auto; }
@media (forced-colors: active) { .osu-card { border: 1px solid CanvasText; } .osu-bar i { background: Highlight; } }
`;
