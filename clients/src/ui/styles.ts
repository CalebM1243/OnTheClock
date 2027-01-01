/**
 * The panel's whole stylesheet, as a string: the extension puts it inside a shadow
 * root (so the draft page's styles can't reach the panel, nor the panel's the page),
 * the dashboard and the demo page put it in a <style> tag.
 *
 * Everything hangs off `.otc`, sizes are in px (a host page's root font size must not
 * resize the panel), and `all: initial` on the root stops inherited page styles. Text
 * sizes are numbers of `--otc-u`: 1 px, except on our own pages, which set it to their
 * `--ot-u` so the panel's text follows the phone's text size setting (#1018).
 */
import { LEFT_CSS } from "./left-over.styles";
import { PLAYER_PIC_CSS } from "./player-pic.styles";
import { STAR_CSS } from "./star.styles";

export const PANEL_CSS = `
.otc, .otc-pill {
  color-scheme: dark;
  --otc-u: 1px;
  --bg: #1f1512; --raised: #2b1f1a; --row: #251a16; --line: #443229; --field: #8a7362; --line-soft: #382a23;
  --text: #f8f1e6; --soft: #d9cbb9; --muted: #c0ae9b; --faint: #b09d8a;
  --accent: #ffb224; --accent-ink: #1f1204; --accent-bg: #3a2710; --accent-line: #6e4f14;
  --good: #7fe0a8; --mid: #ffcb52; --low: #ff8a5c; --link: #9cc4ff; --accent-text: #ffb224; --accent-mark: #ffb224;
  --chip: #3d2d25; --live: #3dd6a3; --notice-bg: #2a1c14; --notice-line: #5a3420; --notice-text: #ffd0b8; --clock-sub: #e2d6bc; --qb-bg: #4a1d3a; --qb: #ff9bd0; --rb-bg: #123d30; --rb: #7fe0a8; --wr-bg: #16305a; --wr: #9cc4ff; --te-bg: #4a2e12; --te: #ffb37a; --k-bg: #3a2f57; --k: #c9b6ff; --def-bg: #3b3320; --def: #e6d28a; --grade-b: #a9cbff; --grade-d-bg: #4a2016; --grade-d: #ffb59a; --bad: #ff9484; --bad-bg: #2e1614; --news-bg: #2a2410; --news-line: #5c4d12; --major-bg: #2c1913; --major-line: #6b3220; --sleeper: #7fe3e0; --sleeper-bg: #0f2627; --watch: #c89bff; --watch-bg: #231a33; --chip-2: #382a23; --card-line: #4a382f; --strong-line: #8a7362; --shadow: rgba(0,0,0,0.45);
}
.otc {
  all: initial;
  display: flex; flex-direction: column; box-sizing: border-box;
  width: 100%; height: 100%; min-height: 0; overflow: hidden;
  background: var(--bg); color: var(--text);
  font: 400 calc(14 * var(--otc-u))/1.35 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font: 400 calc(15 * var(--otc-u))/1.35 Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  -webkit-font-smoothing: antialiased; text-align: left;
}
@media (prefers-contrast: more) { .otc { --muted: var(--soft); --faint: var(--soft); --line: var(--strong-line); --line-soft: var(--strong-line); } }
.otc *, .otc *::before, .otc *::after { box-sizing: border-box; }
:where(.otc) button, :where(.otc) select { font: inherit; color: inherit; }
:where(.otc) button { cursor: pointer; }
.otc button:focus-visible, .otc select:focus-visible, .otc a:focus-visible {
  outline: 2px solid var(--link); outline-offset: 2px;
}
.otc a { color: var(--link); }
.otc .num { font-variant-numeric: tabular-nums; }
.otc-live { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.otc .otc-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.otc .display { font-family: var(--ot-font-head, inherit); }

.otc-main { flex: 1 1 auto; min-width: 0; min-height: calc(800 * var(--otc-u) - 800px); display: flex; flex-direction: column; }
.otc-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px 8px; flex-shrink: 0; flex-wrap: wrap; }
.otc-brand { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: calc(20 * var(--otc-u)); line-height: 1.2; }
.otc-brand svg { color: var(--accent-text); flex-shrink: 0; }
.otc-brand[data-league] { flex: 1 1 0; min-width: 72px; }
.otc-league, .otc-other-name { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.otc-other { flex: 1 0 100%; display: flex; align-items: center; gap: 4px; margin: 0; min-width: 0; font-size: calc(13 * var(--otc-u)); line-height: 1.3; }
.otc-other-when { white-space: nowrap; }
.otc-other .otc-linkbtn { flex-shrink: 0; margin-left: auto; color: var(--text); font-weight: 650; }
.otc-head-right { display: flex; align-items: center; gap: 12px; }
.otc-status { display: flex; align-items: center; gap: 6px; font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); }
.otc-dot[data-tone="live"] { background: var(--live); }
.otc-dot[data-tone="busy"] { background: var(--mid); }
.otc-dot[data-tone="problem"] { background: var(--low); }
.otc-icon-btn { box-shadow: var(--card-shadow, none); width: 32px; height: 32px; padding: 0; border-radius: 10px; border: 0; background: var(--raised); color: var(--muted); display: flex; align-items: center; justify-content: center; }
.otc-icon-btn:hover { color: var(--text); }

/* One height whoever is up, so that a pick coming in changes the words and the color and
   moves nothing below. The person's own turn is the one solid amber block on the screen. */
.otc-clock { box-shadow: var(--card-shadow, none); margin: 0 12px; min-height: 76px; padding: 8px 16px; border-radius: 14px; background: var(--raised); display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-shrink: 0; flex-wrap: wrap; transition: background-color 160ms ease-out; }
.otc-clock[data-mode="mine"] { background: var(--accent); color: var(--accent-ink); animation: otc-your-turn 1.2s ease-out 2; }
@keyframes otc-your-turn { 0% { box-shadow: 0 0 0 0 rgba(255, 178, 36, 0.55); } 100% { box-shadow: 0 0 0 10px rgba(255, 178, 36, 0); } }
/* The person's turn, on a board that has stopped updating: said, but not shouted as live. */
.otc-clock[data-mode="mine"][data-behind="true"] { background: var(--accent-bg); color: var(--text); animation: none; box-shadow: inset 0 0 0 2px var(--accent-mark); }
.otc-clock[data-mode="mine"][data-behind="true"] :is(.otc-clock-sub, .otc-clock-time) { color: inherit; }
.otc-clock:where(:has(.otc-tell)) { position: relative; }
/* Over: one short line, the report is what counts now. */
.otc-clock[data-mode="complete"] { min-height: 0; padding: 10px 16px; } .otc-clock[data-mode="complete"] .otc-clock-head { font-size: calc(15 * var(--otc-u)); }
.otc-tell { flex-shrink: 0; margin-right: -8px; }
.otc-tell summary { display: flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 10px; cursor: pointer; list-style: none; color: var(--soft); }
.otc-tell summary::-webkit-details-marker { display: none; }
.otc-tell[data-on="true"] summary { color: var(--text); box-shadow: inset 0 0 0 2px var(--strong-line); }
.otc-clock[data-mode="mine"] .otc-tell summary { color: var(--accent-ink); }
.otc-clock[data-mode="mine"][data-behind="true"] .otc-tell summary { color: var(--text); }
.otc-tell summary span { margin-left: 6px; max-width: 7em; font-size: calc(13 * var(--otc-u)); line-height: 1.2; text-align: left; }
.otc-tell summary:has(span) { width: auto; min-width: 44px; padding: 0 8px; }
.otc-tell-menu { position: absolute; right: 8px; top: calc(100% - 6px); z-index: 6; min-width: 190px; padding: 10px 14px; border-radius: 12px; background: var(--raised); color: var(--text); border: 1px solid var(--strong-line); box-shadow: 0 12px 30px rgba(0,0,0,0.35); }
.otc-tell-menu p { margin: 0 0 4px; font-weight: 700; font-size: calc(14 * var(--otc-u)); }
.otc-tell-menu label { display: flex; align-items: center; gap: 10px; min-height: 44px; font-size: calc(15 * var(--otc-u)); cursor: pointer; }
.otc-tell-menu input { width: 20px; height: 20px; accent-color: var(--accent); }
.otc-tell-menu small { display: block; max-width: 180px; color: var(--muted); font-size: calc(13 * var(--otc-u)); line-height: 1.3; }
.otc-clock-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1 1 calc(500 * var(--otc-u) - 500px); }
.otc-clock-head { font-weight: 700; font-size: calc(20 * var(--otc-u)); line-height: 1.15; overflow-wrap: anywhere; }
.otc-clock[data-mode="mine"] .otc-clock-head { font-size: calc(24 * var(--otc-u)); }
.otc-clock-sub { font-size: calc(13 * var(--otc-u)); line-height: 1.3; color: var(--muted); overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.otc-clock[data-mode="mine"] .otc-clock-sub { color: var(--accent-ink); font-weight: 600; }
.otc-clock[data-mode="waiting"] .otc-clock-sub { display: block; white-space: nowrap; text-overflow: ellipsis; }
/* The night's words, or the wait, take room of their own: two lines, so little is cut off. */
.otc-clock[data-mode="waiting"][data-long] .otc-clock-sub { display: -webkit-box; white-space: normal; }
.otc-clock-time { font-weight: 700; font-size: calc(32 * var(--otc-u)); line-height: 1; color: var(--soft); flex-shrink: 0; padding: 6px 0; }
.otc-clock[data-mode="mine"] .otc-clock-time { font-size: calc(40 * var(--otc-u)); color: var(--accent-ink); }
/* An auction has no pick clock: the person's money stands in its place, and a player won
   lights the block until the next sale. */
.otc-clock-text[data-now] { position: relative; }
.otc-clock-text[data-now] > span { visibility: hidden; }
.otc-now { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center; gap: 2px; min-width: 0; padding: 0; border: 0; background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer; }
.otc-now::after { content: ""; position: absolute; inset: -10px 0; }
.otc-now-name { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-weight: 700; font-size: calc(20 * var(--otc-u)); line-height: 1.15; }
.otc-now-facts { display: flex; flex-wrap: wrap; gap: 0 4px; font-size: calc(13 * var(--otc-u)); line-height: 1.3; white-space: nowrap; }
.otc-now-time { margin-left: 4px; font-weight: 700; }
.otc-now-time[data-low="true"] { color: var(--low); }
.otc-clock-money { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; flex-shrink: 0; }
.otc-clock-money b { font-weight: 700; font-size: calc(32 * var(--otc-u)); line-height: 1; }
.otc-clock-money span { font-size: calc(13 * var(--otc-u)); line-height: 1.3; color: var(--muted); white-space: nowrap; }
.otc-clock[data-mode="mine"] .otc-clock-money span { color: var(--accent-ink); font-weight: 600; }
.otc-clock[data-mode="mine"][data-behind="true"] .otc-clock-money span { color: inherit; }
.otc-clock[data-won="true"] { background: color-mix(in srgb, var(--good) 18%, var(--raised)); box-shadow: inset 0 0 0 2px var(--good); }
.otc-clock[data-won="true"] :is(.otc-clock-sub, .otc-clock-money span) { color: var(--text); }
.otc-clock-time[data-low="true"] { color: var(--low); }
/* A slow draft's "7 h 59 min": small and on one line, so the headline keeps its width. */
.otc-clock .otc-clock-time[data-long="true"] { font-size: calc(18 * var(--otc-u)); white-space: nowrap; }
.otc-clock[data-mode="mine"] .otc-clock-time[data-low="true"] { margin-right: -8px; padding: 6px 8px; border-radius: 10px; background: var(--accent-ink); color: var(--accent); }

.otc-notice { margin: 12px 12px 0; padding: 12px 16px; border-radius: 14px; background: var(--notice-bg); color: var(--notice-text); font-size: calc(13 * var(--otc-u)); display: flex; gap: 12px; align-items: center; justify-content: space-between; flex-shrink: 0; overflow-wrap: anywhere; }
.otc-notice[data-stacked="true"] { flex-wrap: wrap; }
.otc-notice[data-stacked="true"] > span { flex: 1 1 12em; min-width: 0; }
.otc-notice-extra { flex-basis: 100%; display: flex; }
.otc-notice[data-kind="info"] { background: var(--raised); color: var(--soft); }
.otc-btn { height: 36px; padding: 0 14px; border-radius: 10px; border: 1px solid var(--line); background: var(--raised); color: var(--text); font-size: calc(13 * var(--otc-u)); font-weight: 600; flex-shrink: 0; }
.otc-notice .otc-btn { background: transparent; border-color: currentColor; color: inherit; }
.otc-btn:hover { border-color: var(--faint); } .otc a.otc-btn { color: var(--text); display: inline-flex; align-items: center; text-decoration: none; }
.otc-btn[data-primary="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }

.otc-tabs { display: flex; gap: 4px; margin: 4px 12px 0; flex-shrink: 0; border-bottom: 1px solid var(--line-soft); flex-wrap: wrap; }
.otc-tab { flex: 1 1 calc(100 * var(--otc-u) - 100px); height: 40px; margin-bottom: -1px; border: 0; border-bottom: 3px solid transparent; background: transparent; color: var(--muted); font-size: calc(15 * var(--otc-u)); font-weight: 600; }
.otc-tab:hover { color: var(--text); }
.otc-tab[aria-selected="true"] { color: var(--text); border-bottom-color: var(--accent-mark); }
/* Four tabs take equal shares on a phone; five (with the report) each what its word needs. */
.otc-tab { min-width: min-content; padding: 0 2px; white-space: nowrap; }
.otc-tabs:has(> :nth-child(5)) .otc-tab { flex-basis: auto; }
@media (max-width: 420px) { .otc-tab { font-size: calc(14 * var(--otc-u)); } }
@media (max-width: 360px) { .otc-tabs { gap: 0; margin-inline: 6px; } .otc-tab { flex-basis: auto; font-size: calc(12.5 * var(--otc-u)); } }
.otc-taken { display: flex; align-items: center; gap: 10px; flex-shrink: 0; width: calc(100% - 24px); height: 40px; margin: 4px 12px 0; padding: 0 4px; border: 0; background: transparent; color: var(--muted); font: inherit; font-size: calc(13 * var(--otc-u)); text-align: left; cursor: pointer; }
.otc-taken-names { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-taken-since { flex: none; font-weight: 700; color: var(--soft); white-space: nowrap; }
.otc-taken-since::after { content: " \\203A"; }
.otc-taken:hover { color: var(--text); }
.otc-taken[data-empty="true"] { visibility: hidden; }
.otc-tabs .otc-tab:focus-visible { outline-offset: -3px; border-radius: 6px; }

.otc-body:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-body { position: relative; flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 12px 12px 24px; -webkit-mask-image: linear-gradient(#000 calc(100% - 24px), transparent); mask-image: linear-gradient(#000 calc(100% - 24px), transparent); display: flex; flex-direction: column; gap: 12px; scrollbar-width: thin; scrollbar-color: var(--line) transparent; }
.otc-fade { display: flex; flex-direction: column; gap: 16px; }
.otc-empty { margin: auto; max-width: 320px; text-align: center; color: var(--soft); font-size: calc(15 * var(--otc-u)); line-height: 1.45; display: flex; flex-direction: column; gap: 16px; align-items: center; padding: 24px 0; overflow-wrap: anywhere; }
.otc-wait { display: flex; flex-direction: column; gap: 12px; color: var(--soft); font-size: calc(15 * var(--otc-u)); line-height: 1.45; text-align: center; overflow-wrap: anywhere; }
.otc-wait[data-whole="true"] { margin-top: -12px; }
.otc-shapes, .otc-shape-card, .otc-shape-lines { display: flex; flex-direction: column; gap: 12px; }
@media (prefers-reduced-motion: no-preference) { .otc-shapes { animation: otc-shapes 1.6s ease-in-out infinite alternate; } }
.otc-shape { display: block; height: 12px; border-radius: 6px; background: var(--line); }
.otc-shape[data-is="clock"] { height: 76px; border-radius: 14px; background: var(--raised); }
.otc-shape-tabs { display: flex; justify-content: space-around; padding: 12px 0; border-bottom: 1px solid var(--line-soft); }
.otc-shape-tabs .otc-shape { width: 56px; }
.otc-shape-card { min-height: 232px; box-sizing: border-box; padding: 16px; border-radius: 14px; background: var(--raised); box-shadow: var(--card-shadow, none); }
.otc-shape-pick { display: flex; align-items: center; gap: 12px; }
.otc-shape-lines { flex: 1 1 auto; min-width: 0; }
.otc-shape[data-is="disc"] { width: 64px; height: 64px; border-radius: 50%; flex-shrink: 0; }
.otc-shape[data-is="name"] { height: 24px; width: 80%; }
.otc-shape[data-is="value"] { width: 64px; height: 32px; flex-shrink: 0; }
.otc-shape[data-is="short"] { width: 40%; }
.otc-shape[data-is="long"] { width: 70%; }
@keyframes otc-shapes { from { opacity: 1; } to { opacity: 0.6; } }
.otc-empty-mark { width: 56px; height: 56px; border-radius: 14px; background: var(--raised); color: var(--muted); display: flex; align-items: center; justify-content: center; }
.otc-empty-text::first-letter { text-transform: uppercase; }
.otc-broken { margin: 12px; padding: 24px 16px; border-radius: 14px; background: var(--raised); display: flex; flex-direction: column; align-items: center; gap: 12px; text-align: center; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-broken p { margin: 0; }
.otc-broken-title { font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--text); }
.otc-empty-actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; }
.otc-updating { position: sticky; top: 0; z-index: 3; align-self: center; height: 32px; margin: -4px 0 -40px; padding: 0 14px 0 10px; border-radius: 999px; background: var(--text); color: var(--bg); box-shadow: 0 4px 16px var(--shadow); display: flex; align-items: center; gap: 8px; font-size: calc(13 * var(--otc-u)); font-weight: 600; white-space: nowrap; flex-shrink: 0; }
.otc-body:not([data-scrolled="true"]) > .otc-updating[data-quiet="true"] { visibility: hidden; }
.otc-updating[data-under="card"] { order: 0; top: 0; bottom: auto; width: max-content; margin: -16px auto -32px; }
.otc-updating .otc-spinner { border-color: var(--faint); border-top-color: var(--bg); }
.otc-spinner[data-size="small"] { width: 14px; height: 14px; border-width: 2px; flex-shrink: 0; }
.otc-spinner { width: 24px; height: 24px; border-radius: 50%; border: 2.5px solid var(--line); border-top-color: var(--accent); animation: otc-spin 0.9s linear infinite; }
@keyframes otc-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .otc-spinner { animation-duration: 4s; } .otc-block-time i, .otc-can-bar i { transition: none; } .otc-clock { transition: none; } .otc-clock[data-mode="mine"] { animation: none; } }

.otc-label { font-size: calc(13 * var(--otc-u)); font-weight: 600; color: var(--muted); }
/* The one answer: the lead card, lit from the left the way the season pages light theirs. */
.otc-card { box-shadow: var(--card-shadow, none); border-radius: 14px; background: linear-gradient(100deg, var(--accent-bg), var(--raised) 55%); padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.otc-card-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 4px 8px; min-height: 28px; }
.otc-card-end { display: inline-flex; align-items: center; gap: 12px; margin-left: auto; }
.otc-card-top .otc-label { font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--soft); }
.otc-card[data-mine="true"] .otc-card-top .otc-label { color: var(--accent-text); }
.otc-card-role { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-tossup { margin: 0; align-self: flex-start; padding: 4px 10px; border-radius: 6px; background: var(--chip); color: var(--text); font-size: calc(13 * var(--otc-u)); font-weight: 600; overflow-wrap: anywhere; }
.otc-was { margin: 0; font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-early { margin: 0 0 -6px; font-size: calc(15 * var(--otc-u)); font-weight: 700; }
.otc-gone { margin: 0; font-size: calc(13 * var(--otc-u)); font-weight: 600; color: var(--mid); }
.otc-best { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.otc .op-lead { margin-right: 0; }
.otc-best > .op-lead { margin-right: 4px; }
.otc-best-name { font-weight: 700; font-size: var(--otc-name, calc(24 * var(--otc-u))); line-height: 1.02; letter-spacing: 0; overflow-wrap: anywhere; }
.otc-best-meta { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-best-main { flex: 1 1 calc(400 * var(--otc-u) - 400px); min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.otc-best-value { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; flex-shrink: 0; }
.otc-best-value b { font-weight: 700; font-size: var(--otc-key, calc(32 * var(--otc-u))); line-height: 1; color: var(--good); }
.otc-best-value span { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
/* The best pick, made the moment of the draft: a wash in his team's color behind his face and name,
   then his number and where he starts on a line of their own. The wash is there at once (no fade),
   weaker on a light page, where a thin edge in the same color carries it. */
.otc-card-lead { padding: 10px 16px 14px; gap: 8px; background: radial-gradient(130% 85% at 0% 0%, color-mix(in srgb, var(--pick, var(--accent-bg)) var(--pick-wash, 58%), transparent), transparent 68%), var(--raised); box-shadow: inset 0 var(--pick-edge, 0px) 0 var(--pick, transparent), var(--card-shadow, 0 0 0 0 transparent); }
.otc-lead { flex-direction: column; align-items: stretch; gap: 8px; }
.otc-lead-who { display: flex; align-items: center; gap: 14px; min-width: 0; }
.otc-lead .op-l { --d: var(--otc-face, 64px); }
.otc-lead .op-l .op-disc { box-shadow: 0 0 0 2px var(--raised), 0 0 0 4px color-mix(in srgb, var(--text) 55%, transparent); }
.otc-lead .otc-best-name { line-height: 0.95; text-wrap: balance; overflow-wrap: normal; }
.otc-lead .otc-best-meta { color: var(--soft); }
.otc-lead-band { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 2px 12px; padding-top: 6px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); }
.otc-lead .otc-best-value { flex-direction: row; align-items: baseline; gap: 8px; min-width: 0; }
.otc-lead .otc-best-value span { color: var(--soft); white-space: nowrap; }
/* A lead or a toss-up is words: they get the width, and the role stands at the end of
 * the last line, so the card is no taller than it has to be. */
.otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; column-gap: 8px; row-gap: 0; line-height: 1.25; }
.otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) .otc-best-value { display: contents; }
.otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) .otc-best-value b { grid-column: 1; grid-row: 1 / span 2; }
.otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) .otc-best-value span { grid-column: 2 / -1; white-space: normal; overflow-wrap: anywhere; }
.otc-lead .otc-best-value small { grid-column: 2; align-self: baseline; color: var(--muted); font-size: calc(12 * var(--otc-u)); }
.otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) .otc-card-role { grid-column: 3; grid-row: 2; align-self: baseline; justify-self: end; }
.otc-lead .otc-lead-band[data-band="toss"] .otc-best-value b { color: var(--text); }
/* As tall as a lead, so the card doesn't grow when the whole-draft answer lands. */
.otc-lead .otc-lead-band[data-band="role"] { justify-content: flex-end; }
.otc-card-lead[data-working="true"] .otc-lead .otc-lead-band[data-band="role"] { min-height: calc(39 * var(--otc-u)); box-sizing: border-box; }
/* Where he starts, as a tag: a fact about him, set apart from the number beside it. */
.otc-lead .otc-card-role { font-weight: 600; color: var(--text); white-space: nowrap; padding: 0 9px; border-radius: 999px; box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--text) 22%, transparent); }
.otc-lead .otc-card-role:empty { display: none; }
.otc-level { grid-column: 1 / -1; width: 100%; display: flex; flex-direction: column; gap: 6px; padding-top: 6px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); min-width: 0; }
.otc-level-head { display: flex; align-items: baseline; gap: 8px; }
.otc-level-head b { font-size: calc(20 * var(--otc-u)); line-height: 1.2; }
.otc-level-head .otc-card-role { margin-left: auto; }
.otc-level-more { color: var(--muted); font-size: calc(13 * var(--otc-u)); font-weight: 600; }
.otc-level-tiles { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
.otc-level-tile { flex: 1 1 104px; min-width: 0; display: grid; grid-template-columns: auto minmax(0, 1fr); align-content: start; align-items: center; column-gap: 6px; row-gap: 1px; padding: 6px 8px; border-radius: 8px; background: var(--chip); font-size: calc(12 * var(--otc-u)); line-height: 1.3; overflow-wrap: anywhere; }
.otc-level-tile[data-on] { box-shadow: inset 0 0 0 1.5px color-mix(in srgb, var(--text) 55%, transparent); }
.otc-level-name { grid-column: 1 / -1; font-size: calc(14 * var(--otc-u)); }
.otc-level-meta { grid-column: 1 / -1; color: var(--soft); }
.otc-level-odds { grid-column: 2; grid-row: 1; display: flex; flex-direction: column; line-height: 1.15; color: var(--soft); }
.otc-level-odds b { font-size: calc(14 * var(--otc-u)); }
.otc-level-odds[data-level="low"] b { color: var(--low); } .otc-level-odds[data-level="mid"] b { color: var(--mid); } .otc-level-odds[data-level="high"] b { color: var(--good); }
.otc-level[data-wait] .otc-level-head > :not(.otc-card-role), .otc-level[data-wait] .otc-level-tiles { visibility: hidden; }
.otc-card-lead .otc-reasons { gap: 4px; }
/* An answer still being worked out: the same card, the name a size smaller and quiet, what
   isn't settled yet held in its place unseen, and a thin line moving along the top. */
.otc-card-lead { position: relative; }
.otc-card-lead[data-working="true"]::before { content: ""; position: absolute; top: 0; left: 14px; width: 30%; height: 3px; border-radius: 2px; background: var(--accent-mark); }
@media (prefers-reduced-motion: no-preference) { .otc-card-lead[data-working="true"]::before { animation: otc-working 1.2s ease-in-out infinite alternate; } }
@keyframes otc-working { to { transform: translateX(calc(233.33% - 28px)); } }
.otc-lead .otc-best-name { transform-origin: left center; }
.otc-card-lead[data-working="true"] .otc-best-name { transform: scale(0.84); color: var(--soft); }
.otc-card-lead[data-working="true"] :is(.otc-lead-band, .otc-level, .otc-tossup, .otc-early, .otc-reasons-row, .otc-why) { visibility: hidden; }
.otc-card-lead .otc-best-main { position: relative; }
.otc-card-lead .otc-sofar { position: absolute; right: 0; top: 0; }
.otc-next-held { min-height: 44px; }
.otc-reasons-row { display: flex; align-items: flex-end; gap: 8px; }
.otc-reasons-row > ul { flex: 1 1 auto; min-width: 0; }
.otc-reasons-why { flex-shrink: 0; height: 44px; min-width: 44px; margin-block: -4px; padding: 0 2px 0 10px; border: 0; border-radius: 10px; background: none; color: var(--accent-text); font-size: calc(13 * var(--otc-u)); font-weight: 700; cursor: pointer; }
.otc-reasons-why::after { content: ""; display: inline-block; width: 6px; height: 6px; margin: 0 2px 1px 7px; border: solid currentColor; border-width: 1.5px 1.5px 0 0; transform: rotate(45deg); }
.otc-reasons-why[aria-expanded="true"]::after { transform: rotate(135deg) translate(-2px, 2px); }
.otc-landed-next { margin: 0; font-size: calc(15 * var(--otc-u)); color: var(--soft); }
.otc-landed .otc-lead .otc-best-value b { color: var(--text); }
.otc-head-short, .otc-notice-short, .otc-tight { display: none; }
/* A phone on the person's own turn: the second choice stays in the first screen. */
@media (max-width: 600px) {
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > ul { gap: 0; min-height: 2.7em; max-height: 2.7em; overflow: hidden; flex-wrap: wrap; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > ul > li { width: 100%; }
  /* "Why" stands on the first reason's line (20 px of its 44). */
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] { align-items: flex-start; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > .otc-reasons-why { margin-block: -12px; }
  .otc-table[data-turn="true"] .otc-role-rest { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .otc-card-lead[data-turn="true"][data-was="true"] .otc-reasons-row[data-open="false"] > ul { min-height: 1.35em; max-height: 1.35em; }
  .otc-card-lead[data-turn="true"] .otc-was { margin-top: -2px; line-height: 20px; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] ~ .otc-why { display: none; }
  .otc-card-lead[data-turn="true"] { --otc-name: calc(28 * var(--otc-u)); --otc-face: 52px; --otc-key: calc(28 * var(--otc-u)); }
  .otc-table[data-turn="true"] .otc-head-short { display: inline; }
  .otc-table[data-turn="true"] .otc-head-full { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .otc-table[data-cols^="options"][data-turn="true"] .otc-row-head { white-space: nowrap; }
  .otc-table[data-cols="options"][data-turn="true"] :is(.otc-row, .otc-row-head) { grid-template-columns: minmax(0, 1fr) calc(24px + 28 * var(--otc-u)) calc(24px + 28 * var(--otc-u)); }
  .otc-table[data-cols="options-plain"][data-turn="true"] :is(.otc-row, .otc-row-head) { grid-template-columns: minmax(0, 1fr) calc(24px + 28 * var(--otc-u)); }
  .otc-notice[data-turn="true"] { margin-top: 8px; padding-block: 10px; }
  .otc-notice[data-turn="true"] .otc-notice-short { display: inline; flex: 1 1 12em; min-width: 0; }
  .otc-notice[data-turn="true"] .otc-notice-words { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; flex: none; }
}
/* Beside the team rails there is room: his number stands to the right of his name. */
.otc:is([data-rails="team"], [data-rails="both"]) .otc-card-lead { padding: 16px 24px 20px; gap: 10px; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; column-gap: 24px; --otc-name: min(calc(56 * var(--otc-u)), max(56px, 5vw)); --otc-key: min(calc(64 * var(--otc-u)), max(64px, 6vw)); --otc-face: 96px; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead-who { gap: 20px; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead-band { flex-direction: column; flex-wrap: nowrap; align-items: flex-end; gap: 4px; padding: 0; border: 0; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead .otc-best-value { flex-direction: column; align-items: flex-end; gap: 0; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) { display: flex; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead .otc-lead-band:is([data-band="lead"], [data-band="toss"]) .otc-best-value { display: flex; max-width: 16em; text-align: right; }
/* A sentence, not a number: it gives way to the name, which has no place to break. */
.otc:is([data-rails="team"], [data-rails="both"]) .otc-block .otc-lead { grid-template-columns: minmax(0, 1fr) fit-content(42%); }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-lead .otc-block-verdict { align-items: flex-end; max-width: 340px; padding: 0; border: 0; text-align: right; --otc-key: calc(44 * var(--otc-u)); }
/* Too narrow for a long name beside its number: the number goes under the name. */
@media (max-width: 360px) { .otc-best { flex-wrap: wrap; row-gap: 8px; } .otc-best-main { flex: 1 1 calc(400 * var(--otc-u) - 280px); } .otc-best-value { flex: 1 0 100%; flex-direction: row; align-items: baseline; gap: 8px; } .otc-best-name { font-size: min(var(--otc-name, calc(24 * var(--otc-u))), calc(28 * var(--otc-u))); } }
.otc-reasons { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; font-size: calc(15 * var(--otc-u)); line-height: 1.35; color: var(--text); }
.otc-reasons li { text-wrap: balance; }
/* Positioned, so the list cuts off a held-back reason's unseen words with the rest of it. */
.otc-reasons li { position: relative; display: flex; gap: 10px; overflow-wrap: anywhere; }
.otc-reason-stop, .otc-reasons li[data-lead] .otc-reason-rest { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.otc-reasons li + li[data-lead] { order: 1; min-height: 3em; }
.otc-reasons li[data-lead] .otc-reason-stop { position: static; width: auto; height: auto; clip-path: none; }
.otc-reasons li::before { content: ""; flex-shrink: 0; width: 6px; height: 6px; margin-top: 7px; border-radius: 50%; background: var(--accent-mark); }

.otc-plan-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-plan-row { display: grid; grid-template-columns: minmax(0, 1fr) 72px; gap: 0 8px; align-items: start; padding: 10px 0; border-top: 1px solid var(--line-soft); }
.otc-plan-row:first-child { border-top: 0; padding-top: 0; }
.otc-plan-row:last-child { padding-bottom: 0; }
.otc-plan-odds { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; min-height: 40px; justify-content: center; }
.otc-plan-odds .otc-chance { width: 100%; }
.otc-plan-apart { grid-column: 1 / -1; font-size: calc(13 * var(--otc-u)); color: var(--muted); padding-bottom: 8px; }
.otc-plan-note { margin: 0; font-size: calc(13 * var(--otc-u)); line-height: 1.4; color: var(--muted); }
.otc-plan-flag { font-size: calc(12 * var(--otc-u)); font-weight: 700; line-height: 1.2; text-align: right; color: var(--accent-text); }

.otc-pos { font-weight: 750; color: var(--soft); }
.otc-pos[data-pos="QB"] { color: var(--qb); }
.otc-pos[data-pos="RB"] { color: var(--rb); }
.otc-pos[data-pos="WR"] { color: var(--wr); }
.otc-pos[data-pos="TE"] { color: var(--te); }
.otc-pos[data-pos="K"] { color: var(--k); }
.otc-pos[data-pos="DEF"] { color: var(--def); }

.otc-table { display: flex; flex-direction: column; }
.otc-row, .otc-row-head { display: grid; gap: 0 10px; align-items: center; padding: 9px 4px; }
.otc-row { min-height: 60px; border-top: 1px solid var(--line-soft); }
.otc-row-head { padding: 0 4px 8px; align-items: end; }
.otc-row-head > :first-child { font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--soft); }
.otc-row-head > * { line-height: 1.2; }
.otc-table[data-cols="options"] .otc-row, .otc-table[data-cols="options"] .otc-row-head { grid-template-columns: minmax(0, 1fr) calc(28px + 16 * var(--otc-u)) calc(52px + 12 * var(--otc-u)); }
.otc-table[data-cols="options-plain"] .otc-row, .otc-table[data-cols="options-plain"] .otc-row-head { grid-template-columns: minmax(0, 1fr) calc(20px + 20 * var(--otc-u)); }
.otc-table[data-cols="odds"] .otc-row, .otc-table[data-cols="odds"] .otc-row-head { grid-template-columns: minmax(0, 1fr) calc(16px + 20 * var(--otc-u)) calc(34px + 26 * var(--otc-u)) calc(34px + 26 * var(--otc-u)); }
.otc-table[data-cols="odds-one"] .otc-row, .otc-table[data-cols="odds-one"] .otc-row-head { grid-template-columns: minmax(0, 1fr) calc(24px + 20 * var(--otc-u)) calc(54px + 30 * var(--otc-u)); }
.otc-table[data-cols="auction"] .otc-row, .otc-table[data-cols="auction"] .otc-row-head { grid-template-columns: minmax(0, 1fr) calc(24px + 24 * var(--otc-u)) calc(34px + 30 * var(--otc-u)); }
/* Large text: the player takes the whole line, his numbers stand under it with their headings. */
.otc-table { container-type: inline-size; }
@container (max-width: 16em) {
  .otc-table > * > :nth-child(1) { grid-column: 1 / -1; }
  .otc-table > * > :nth-child(2) { grid-column: 2; }
  .otc-table > * > :nth-child(3) { grid-column: 3; }
}
.otc-right, .otc-row-head > :last-child:not(:first-child) { text-align: right; }
.otc-table[data-cols^="options"] .otc-row { align-items: start; }
.otc-table[data-cols^="options"] .otc-row > [role="cell"]:not(:first-child) { min-height: 40px; display: flex; align-items: center; }
.otc-table[data-cols^="options"] .otc-row > .otc-right { justify-content: flex-end; }
.otc-table[data-cols^="options"] .otc-row > [role="cell"] > .otc-chance { flex: 1 1 auto; }
.otc-money { font-family: var(--ot-font-head, inherit); font-size: calc(20 * var(--otc-u)); font-weight: 700; color: var(--text); }
.otc-money[data-bargain="true"] { color: var(--good); }
.otc-row[data-letgo="true"] .otc-player-name, .otc-row[data-letgo="true"] .otc-money { color: var(--faint); }
.otc-row[data-letgo="true"] .op-pic { opacity: 0.6; }
.otc-most { margin: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 8px; font-size: calc(15 * var(--otc-u)); color: var(--soft); }
.otc-money-card .otc-heat { text-wrap: pretty; }
.otc-most b { font-weight: 700; font-size: calc(24 * var(--otc-u)); line-height: 1; color: var(--text); }
.otc-money-card { background: var(--raised); }
.otc-heat { margin: 0; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-dynasty { box-shadow: var(--card-shadow, none); display: flex; flex-direction: column; gap: 4px; padding: 12px 16px; border-radius: 14px; background: var(--raised); }
.otc-dynasty-title { font-size: calc(15 * var(--otc-u)); font-weight: 600; color: var(--soft); }
.otc-dynasty-note { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-dynasty-line { display: block; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-limit-note { display: block; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
[role="cell"] > .otc-player .otc-limit-note { white-space: normal; }
.otc-fill[data-lead="true"] { padding-block: 16px; box-shadow: inset 4px 0 0 var(--accent-mark), var(--card-shadow, 0 0 0 0 transparent); }
.otc-fill[data-lead="true"] .otc-dynasty-title { font-size: calc(19 * var(--otc-u)); color: var(--text); }
.otc-plan-who > .otc-dynasty-line, [role="cell"] > .otc-dynasty-line, .otc-plan-who > .otc-why, [role="cell"] > .otc-why, .otc-plan-who > .otc-news, [role="cell"] > .otc-news { margin-left: 52px; }
/* The player up for bids stands where a snake draft's best pick does, on the same card. Lit
   while he is one to bid on; plain once he is one to let go, so a glance tells them apart. */
.otc-block[data-verdict="letGo"] { background: var(--raised); box-shadow: var(--card-shadow, none); }
.otc-block[data-verdict="bid"] .otc-card-top .otc-label { color: var(--accent-text); }
.otc-block .otc-card-role { font-family: var(--ot-font-head, inherit); font-size: calc(24 * var(--otc-u)); font-weight: 700; line-height: 1; color: var(--soft); }
.otc-block .otc-card-role[data-low="true"] { color: var(--low); }
.otc-block-verdict { display: flex; flex-direction: column; gap: 4px; padding-top: 10px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); }
.otc-block-verdict b { font-weight: 700; font-size: var(--otc-key, calc(32 * var(--otc-u))); line-height: 1; color: var(--text); }
.otc-block[data-verdict="letGo"] .otc-block-verdict b { color: var(--soft); }
.otc-block[data-verdict="lead"] .otc-block-verdict b { color: var(--good); }
.otc-block-verdict span { font-size: calc(15 * var(--otc-u)); color: var(--soft); overflow-wrap: anywhere; text-wrap: balance; }
/* The high bid is what changes while everyone bids: a number to read at a glance. */
.otc-high { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 6px; min-width: 0; margin-top: 4px; font-size: calc(15 * var(--otc-u)); line-height: 1.2; color: var(--soft); overflow-wrap: anywhere; }
.otc-high b { font-size: calc(24 * var(--otc-u)); font-weight: 700; line-height: 1; color: var(--text); }
.otc-high-by { display: inline-block; min-width: 0; }
.otc-high[data-mine="true"] :is(b, .otc-high-by) { color: var(--good); }
.otc-block-time { flex: none; height: 3px; margin-top: -4px; border-radius: 2px; background: color-mix(in srgb, var(--text) 12%, transparent); overflow: hidden; }
.otc-block-time i { display: block; height: 100%; border-radius: inherit; background: var(--soft); transform: scaleX(var(--left)); transform-origin: 0 50%; transition: transform 1s linear; }
.otc-block-time[data-low="true"] i { background: var(--low); }
/* A sale has the block card's place and shape, so the list under it stays where it is. */
.otc-sold { background: linear-gradient(160deg, color-mix(in srgb, var(--pick) 22%, var(--raised)), var(--raised) 60%); }
.otc-sold[data-verdict="won"] { background: color-mix(in srgb, var(--good) 18%, var(--raised)); box-shadow: inset 0 0 0 2px var(--good); }
.otc-sold[data-verdict="won"] :is(.otc-label, .otc-block-verdict b) { color: var(--good); }
.otc-spent { display: flex; flex-direction: column; gap: 8px; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-spent-title { font-size: calc(15 * var(--otc-u)); color: var(--text); }
.otc-spent-bar { display: flex; gap: 2px; height: 10px; border-radius: 5px; overflow: hidden; }
.otc-spent-bar i { flex: 0 1 0; min-width: 3px; background: currentColor; }
.otc-spent-bar i[data-left] { background: var(--line-soft); }
.otc-spent ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 4px 16px; }
/* What each team has left, its bar beside the richest team's; those who can't go over the
   high bid step back. */
.otc-left { flex: none; margin-left: auto; font-size: calc(19 * var(--otc-u)); font-weight: 700; line-height: 1.1; color: var(--text); }
.otc-can { flex: 1 1 auto; min-width: 0; display: flex; align-items: center; gap: 10px; font-size: calc(13 * var(--otc-u)); line-height: 1.3; color: var(--muted); }
.otc-can-bar { flex: 1 1 0; min-width: 24px; height: 4px; border-radius: 2px; background: var(--line-soft); overflow: hidden; }
.otc-can-bar i { display: block; height: 100%; border-radius: inherit; background: var(--faint); transform: scaleX(var(--left)); transform-origin: 0 50%; transition: transform 300ms ease-out; }
.otc-can-words { flex: 0 0 auto; min-width: 8.4em; }
[data-standing="in"] > * > .otc-can .otc-can-bar i, [data-standing="in"] > .otc-can .otc-can-bar i { background: var(--soft); }
[data-standing="high"] .otc-can-bar i { background: var(--accent-mark); }
[data-standing="high"] .otc-can-words { font-weight: 650; color: var(--accent-text); }
[data-standing="out"] :is(.otc-left, .otc-turn-name, .otc-opp-name) { color: var(--muted); font-weight: 600; }
.otc-nominate { display: flex; flex-direction: column; gap: 4px; padding: 0 4px; }
.otc-nominate h3 { margin: 0; font-size: calc(20 * var(--otc-u)); font-weight: 700; line-height: 1.15; }
.otc-nominate p { margin: 0 0 8px; font-size: calc(13 * var(--otc-u)); line-height: 1.35; color: var(--muted); }
.otc-player { display: flex; align-items: center; gap: 12px; min-width: 0; min-height: 40px; }
.otc-player-text { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.otc-sofar { font-size: calc(13 * var(--otc-u)); font-weight: 600; color: var(--muted); }
.otc-name-line { display: flex; flex-wrap: wrap; align-items: center; column-gap: 6px; row-gap: 2px; min-width: 0; }
.otc-name-line > .otc-player-name, .otc-name-line > .otc-best-name { min-width: 0; }
.otc .otc-injury { position: relative; margin: 0; border: 0; font-family: inherit; cursor: pointer; }
.otc .otc-injury::after { content: ""; position: absolute; inset: -5px -3px; }
.otc-injury-detail { flex-basis: 100%; font-size: calc(13 * var(--otc-u)); line-height: 1.4; color: var(--soft); }
.otc-player-name { font-size: calc(15 * var(--otc-u)); font-weight: 650; line-height: 1.25; overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.otc-player-sub { font-size: calc(13 * var(--otc-u)); line-height: 1.3; color: var(--muted); overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
.otc-behind { font-size: calc(15 * var(--otc-u)); color: var(--soft); }
/* The number first, and under it the same as a bar: the eye runs down one column. */
.otc-chance { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; }
.otc-bar { display: block; width: 100%; height: 4px; border-radius: 2px; background: var(--chip); overflow: hidden; }
.otc-bar i { display: block; height: 100%; border-radius: 2px; }
@media (forced-colors: active) { .otc-bar { box-sizing: border-box; height: 8px; border: 1px solid CanvasText; } .otc-bar i { forced-color-adjust: none; background: CanvasText !important; } }
.otc-chance b { font-size: calc(15 * var(--otc-u)); font-weight: 700; line-height: 1.2; }
.otc-chance[data-level="low"] i { background: var(--low); } .otc-chance[data-level="low"] b { color: var(--low); }
.otc-chance[data-level="mid"] i { background: var(--mid); } .otc-chance[data-level="mid"] b { color: var(--mid); }
.otc-chance[data-level="high"] i { background: var(--good); } .otc-chance[data-level="high"] b { color: var(--good); }
.otc-dash { display: block; width: 100%; color: var(--faint); font-size: calc(15 * var(--otc-u)); text-align: right; }

.otc-notes { display: flex; flex-direction: column; gap: 4px; font-size: calc(13 * var(--otc-u)); color: var(--faint); padding: 0 4px; overflow-wrap: anywhere; }
.otc-more { align-self: center; }
.otc-finder { display: flex; flex-direction: column; gap: 8px; }
@media (max-width: 600px) { .otc-fade[data-open] { padding-bottom: 55vh; } .otc-fade[data-open] .otc-finder ~ .otc-nominate { display: none; } .otc-body:has(.otc-fade[data-open]) .otc-updating { top: 100px; } }
.otc-finder-top { display: flex; gap: 8px; align-items: center; }
.otc-find-open { display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 10px; border-radius: 10px; border: 0; background: var(--chip); color: var(--text); font-size: calc(13 * var(--otc-u)); font-weight: 600; }
.otc-find-open[aria-expanded="true"] { background: var(--text); color: var(--bg); }
.otc-find-open:focus-visible { outline: 2px solid var(--link); outline-offset: 1px; }
.otc-find-input { flex: 1 1 auto; min-width: 0; height: 44px; padding: 0 14px; border-radius: 10px; border: 1px solid var(--field); background: var(--row); color: var(--text); font-size: calc(16 * var(--otc-u)); }
.otc-find-input::placeholder { color: var(--muted); }
.otc-find-input::-webkit-search-cancel-button { -webkit-appearance: none; appearance: none; }
.otc-find-input:focus-visible, .otc-find-btn:focus-visible { outline: 2px solid var(--link); outline-offset: 1px; }
.otc-find-pos { display: flex; flex-wrap: wrap; gap: 4px; }
.otc-find-btn { height: 32px; min-width: 44px; padding: 0 12px; border-radius: 10px; border: 0; background: var(--raised); color: var(--soft); font-size: calc(13 * var(--otc-u)); font-weight: 600; }
.otc-find-btn[aria-pressed="true"] { background: var(--text); color: var(--bg); }
.otc-found-note { margin: 0; font-size: calc(13 * var(--otc-u)); font-weight: 600; color: var(--mid); }
/* "My list": the star at the end of a player's row, the filter beside the positions, and the
   one line on the Advice tab. */
.otc-starred { display: flex; align-items: center; gap: 2px; min-width: 0; }
.otc-starred > .otc-player { flex: 1 1 auto; }
.otc-starred .otc-player-name { -webkit-line-clamp: 3; }
${STAR_CSS}
.otc-star { width: 36px; height: 40px; margin-right: -6px; border-radius: 10px; color: var(--muted); }
.otc-star:hover { color: var(--text); }
.otc-star[aria-pressed="true"] { color: var(--accent-text); }
.otc-find-mine[aria-pressed="true"] svg, .otc-mine-label svg { fill: currentColor; }
.otc-star[data-failed="true"] { color: var(--bad); }
/* The narrowest phones with two chance columns: the name needs the picture's room more than the picture does. */
@container (max-width: 21em) { .otc-table[data-cols="odds"] .otc-starred .op-lead { display: none; } }
/* The tightest panel beside a draft room: the name and its star need the usual pick's place too. Under 16em the numbers stand under the name (above), one place further left. */
@container (max-width: 17.5em) {
  .otc-table[data-cols="odds"]:has(.otc-star) :is(.otc-row, .otc-row-head) { grid-template-columns: minmax(0, 1fr) calc(34px + 26 * var(--otc-u)) calc(34px + 26 * var(--otc-u)); }
  .otc-table[data-cols="odds"]:has(.otc-star) > * > :nth-child(2) { display: none; }
}
@container (max-width: 16em) {
  .otc-table[data-cols="odds"]:has(.otc-star) > * > :nth-child(3) { grid-column: 2; }
  .otc-table[data-cols="odds"]:has(.otc-star) > * > :nth-child(4) { grid-column: 3; }
}
.otc-star:focus-visible, .otc-mine-line:focus-visible { outline: 2px solid var(--link); outline-offset: 1px; }
.otc-going { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; margin: 10px 4px 2px; font-size: calc(13 * var(--otc-u)); line-height: 1.4; color: var(--muted); }
.otc-going-head { font-weight: 600; }
.otc-going-one { white-space: nowrap; }
.otc-going-one b { font-weight: 700; color: var(--soft); }
.otc-going-one[data-chosen="true"], .otc-going-one[data-chosen="true"] b { color: var(--text); font-weight: 700; }
.otc-wait { margin: 10px 4px 2px; font-size: calc(13 * var(--otc-u)); line-height: 1.4; }
.otc-wait-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 8px; margin: 0; color: var(--muted); }
.otc-wait-head b { color: var(--text); }
.otc-wait-most { font-style: normal; }
.otc-wait ul { list-style: none; margin: 4px 0 0; padding: 0; }
.otc-wait-row { display: grid; grid-template-columns: 2.6em minmax(0, 1fr) auto 3em; align-items: center; gap: 0 8px; width: 100%; min-height: 44px; padding: 4px 6px; border: 0; border-radius: var(--ot-radius-sm); background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer; }
.otc-wait-row[aria-pressed="true"] { background: var(--ot-raised); }
.otc-wait-row[data-full] { opacity: 0.6; }
.otc-wait-row:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-wait-pos { font-weight: 700; }
.otc-wait-bars { display: flex; flex-direction: column; gap: 3px; }
.otc-wait-bars span { display: block; height: 5px; border-radius: var(--ot-radius-sm); background: var(--muted); }
.otc-wait-bars span + span { background: var(--link); }
.otc-wait-num { color: var(--muted); white-space: nowrap; }
.otc-wait-drop { text-align: right; }
.otc-wait-row small { grid-column: 2 / -1; color: var(--muted); }
.otc-wait-row small:empty { display: none; }
.otc-wait-note, .otc-waitline { margin: 4px 0 0; color: var(--muted); }
.otc-waitline { padding: 0 var(--ot-space-3) var(--ot-space-2); font-size: calc(13 * var(--otc-u)); }
@media (max-width: 600px) { .otc-wait { margin-top: 0; gap: 0; } }
/* Folded, where the panel is narrow: one row, each position and its drop, so the players stay on screen. */
.otc-wait-show { align-self: flex-end; margin-block: 0; }
.otc-wait[data-open="false"] { margin-top: 0; gap: 0; flex-direction: row; align-items: center; }
.otc-wait[data-open="false"] .otc-wait-head { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.otc-wait[data-open="false"] ul { display: flex; flex: 1; min-width: 0; gap: 4px; margin: 0; overflow-x: auto; scrollbar-width: none; }
.otc-wait[data-open="false"] li { flex: 1 0 auto; }
.otc-wait[data-open="false"] .otc-wait-row { display: flex; justify-content: center; gap: 4px; }
.otc-wait[data-open="false"] :is(.otc-wait-bars, .otc-wait-num, .otc-wait-row small, .otc-wait-note) { display: none; }
.otc-find-mine { display: inline-flex; align-items: center; justify-content: center; gap: 5px; margin-right: 6px; }
.otc-find-mine[aria-pressed="true"] { background: var(--accent); color: var(--accent-ink); }
.otc-find-mine svg { width: 14px; height: 14px; fill: none; }
.otc-mine-line { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; margin: 8px 0 0; padding: 0 12px; border: 0; border-radius: 12px; background: var(--raised); color: var(--text); font: inherit; font-size: calc(13 * var(--otc-u)); text-align: left; cursor: pointer; }
.otc-mine-label { flex: none; display: inline-flex; align-items: center; gap: 6px; font-weight: 700; color: var(--accent-text); }
.otc-mine-label svg { width: 14px; height: 14px; }
.otc-mine-line { container-type: inline-size; }
.otc-mine-names { flex: 1 1 auto; min-width: 0; display: flex; gap: 12px; overflow: hidden; }
.otc-mine-one { display: inline-flex; gap: 5px; min-width: 0; font-weight: 600; white-space: nowrap; }
.otc-mine-one > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.otc-mine-one b { flex: none; font-weight: 700; }
.otc-mine-one[data-level="low"] b { color: var(--low); } .otc-mine-one[data-level="mid"] b { color: var(--mid); } .otc-mine-one[data-level="high"] b { color: var(--good); }
.otc-mine-rest { flex: none; color: var(--muted); font-weight: 600; white-space: nowrap; }
.otc-mine-rest:empty, .otc-mine-line [data-wide="true"] { display: none; }
@container (min-width: 560px) {
  .otc-mine-line .otc-mine-one[data-wide="true"] { display: inline-flex; }
  .otc-mine-line .otc-mine-rest[data-wide="true"]:not(:empty) { display: inline; }
  .otc-mine-line .otc-mine-rest[data-wide="false"] { display: none; }
}
@media (forced-colors: active) { .otc-star[aria-pressed="true"] { color: Highlight; } }
.otc-gonelist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-gonelist li { display: flex; gap: 12px; align-items: center; justify-content: space-between; min-height: 60px; padding: 9px 4px; border-top: 1px solid var(--line-soft); }
.otc-gone-by { font-size: calc(13 * var(--otc-u)); font-weight: 600; color: var(--mid); text-align: right; overflow-wrap: anywhere; }

.otc-opps { box-shadow: var(--card-shadow, none); border-radius: 14px; background: var(--raised); display: flex; flex-direction: column; flex-shrink: 0; overflow: hidden; }
.otc-opps[data-after="true"] { background: var(--row); }
.otc-opps[data-after="true"] .otc-opp-name { color: var(--soft); }
.otc-opp { padding: 7px 10px; display: flex; flex-direction: column; gap: 4px; }
.otc-opp + .otc-opp { border-top: 1px solid var(--line-soft); }
.otc-opp[data-clock="true"] { background: linear-gradient(100deg, var(--accent-bg), var(--raised) 55%); }
.otc-opp-top { display: flex; align-items: center; gap: 8px; }
.otc-opp-name { font-size: calc(15 * var(--otc-u)); font-weight: 650; min-width: 0; overflow-wrap: anywhere; }
.otc-opp-top .otc-badge { flex-shrink: 0; white-space: nowrap; }
.otc-opp-pick { font-size: calc(13 * var(--otc-u)); color: var(--muted); margin-left: auto; text-align: right; }
.otc-opp-sub { display: flex; align-items: center; gap: 6px; font-size: calc(13 * var(--otc-u)); min-height: 28px; }
.otc-opp-roster { flex: 1 1 0; min-width: 0; display: flex; flex-wrap: wrap; gap: 0 6px; line-height: calc(16 * var(--otc-u)); color: var(--muted); }
.otc-opp-count { white-space: nowrap; color: var(--text); }
.otc-opp-count[data-none="true"], .otc-opp-count[data-none="true"] .otc-pos { color: var(--muted); }
/* The button is as tall as a finger needs; what is drawn in it keeps the row short. */
.otc-opp-who { flex-shrink: 0; display: inline-flex; align-items: center; height: 28px; padding: 0; border: 0; background: none; color: var(--soft); font: inherit; font-size: calc(12 * var(--otc-u)); font-weight: 600; cursor: pointer; }
.otc-opp-who > span:not(.otc-sr) { display: inline-flex; align-items: center; gap: 3px; height: 26px; padding: 0 5px 0 7px; border: 1px solid var(--line); border-radius: 8px; white-space: nowrap; }
.otc-opp-who:hover > span { color: var(--text); border-color: var(--faint); }
.otc-opp-habits { margin: 0; padding: 0; list-style: none; font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-opp-habits li::before { content: "• "; }
.otc-badge { font-size: calc(12 * var(--otc-u)); font-weight: 700; padding: 2px 8px; border-radius: 6px; background: var(--chip); color: var(--soft); }
.otc-tag { display: inline-block; margin-left: 6px; font-family: Inter, system-ui, sans-serif; font-size: calc(12 * var(--otc-u)); font-weight: 700; line-height: 1.4; padding: 1px 6px; border-radius: 6px; vertical-align: 1px; white-space: nowrap; }
.otc-tag[data-tag="target"] { color: var(--accent-text); background: var(--accent-bg); }
.otc-tag[data-tag="avoid"] { color: var(--bad); background: var(--bad-bg); }
.otc-tag[data-tag="sleeper"] { color: var(--sleeper); background: var(--sleeper-bg); }
.otc-tag[data-tag="watch"] { color: var(--watch); background: var(--watch-bg); }
.otc-tag[data-tag="note"] { color: var(--soft); background: var(--chip); }
.otc-badge[data-kind="clock"] { background: var(--accent); color: var(--accent-ink); }
.otc-seg { display: flex; gap: 2px; padding: 2px; border-radius: 10px; background: var(--bg); }
.otc-seg[data-busy="true"] { opacity: 0.6; }
.otc-seg-btn { flex: 1 1 0; height: 28px; padding: 0 6px; border-radius: 8px; border: 0; background: transparent; color: var(--muted); font-size: calc(13 * var(--otc-u)); font-weight: 600; white-space: nowrap; }
.otc-seg-btn:hover:not([aria-disabled="true"]) { color: var(--text); }
.otc-seg-btn[aria-checked="true"] { background: var(--chip); color: var(--text); }
.otc-seg-btn[aria-disabled="true"] { cursor: default; }
.otc-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.otc-chip { font-size: calc(13 * var(--otc-u)); padding: 4px 8px; border-radius: 6px; background: var(--chip-2); color: var(--soft); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-chip b { font-weight: 700; color: var(--text); margin-left: 2px; }
.otc-opp-likely { display: flex; align-items: center; gap: 6px; }
.otc-opp-likely .otc-chips { min-width: 0; }
.otc-opp-at { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-opp-likely[data-brief="true"] { flex-wrap: wrap; align-items: baseline; gap: 0 8px; line-height: 1.35; }
.otc-opp-likely[data-brief="true"] .otc-opp-at { white-space: nowrap; }
.otc-opp-likely[data-brief="true"] .otc-chips { display: contents; }
.otc-opp-likely[data-brief="true"] .otc-chip { padding: 0; background: none; }
.otc-divider { display: flex; align-items: center; gap: 12px; }
.otc-findings { margin: 2px 0 0; padding: 12px 0 0; list-style: none; display: flex; flex-direction: column; gap: 12px; border-top: 1px solid var(--line-soft); font-size: calc(13 * var(--otc-u)); line-height: 1.4; }
.otc-findings li { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.otc-finding-head { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: baseline; color: var(--muted); }
.otc-finding-head b { color: var(--soft); font-weight: 600; }
.otc-finding-sure { color: var(--faint); font-size: calc(13 * var(--otc-u)); }
.otc-finding-text { color: var(--soft); overflow-wrap: anywhere; }
.otc-finding-links { display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: calc(13 * var(--otc-u)); }
.otc-finding-links a { display: inline-flex; align-items: center; min-height: 24px; color: var(--muted); text-decoration: underline; text-underline-offset: 2px; overflow-wrap: anywhere; }
.otc-why { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-why summary { cursor: pointer; width: fit-content; list-style: none; line-height: 24px; }
.otc-why summary::-webkit-details-marker { display: none; }
.otc-why summary::before { content: ""; display: inline-block; width: 6px; height: 6px; margin: 0 10px 2px 2px; border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(-45deg); }
.otc-why[open] summary::before { transform: translateY(-3px) rotate(45deg); }
.otc-why .otc-findings { border-top: none; padding-top: 6px; }
.otc-why[data-named="true"] { padding-top: 8px; border-top: 1px solid var(--line-soft); color: var(--soft); }
.otc-why[data-named="true"] summary { width: auto; }
.otc-news { margin-top: 2px; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-news summary { cursor: pointer; width: fit-content; list-style: none; line-height: 24px; }
.otc-news summary::-webkit-details-marker { display: none; }
.otc-news-badge { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 6px; font-size: calc(12 * var(--otc-u)); font-weight: 700; line-height: 1.5; color: var(--mid); background: var(--news-bg); }
.otc-news-badge::before { content: "!"; font-weight: 800; }
.otc-news[data-major="true"] .otc-news-badge { color: var(--low); background: var(--major-bg); }
.otc-news[open] { display: flex; flex-direction: column; gap: 4px; }
.otc-news-text { color: var(--soft); overflow-wrap: anywhere; line-height: 1.4; }
.otc-news-note { color: var(--faint); font-size: calc(13 * var(--otc-u)); }
.otc-divider::before, .otc-divider::after { content: ""; flex: 1 1 0; height: 1px; background: var(--line-soft); }

button.otc-foot { all: unset; box-sizing: border-box; display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 64px; padding: 10px 16px; background: var(--raised); font-size: calc(13 * var(--otc-u)); color: var(--muted); flex-shrink: 0; cursor: pointer; }
button.otc-foot:hover .otc-foot-arrow { color: var(--text); }
button.otc-foot:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-foot-main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.otc-foot-line { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
.otc-foot-title { font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--text); white-space: nowrap; }
.otc-foot-text { min-width: 0; line-height: 1.35; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-foot-arrow { color: var(--muted); flex-shrink: 0; }
.otc-strip { display: flex; gap: 4px; }
.otc-strip i { flex: 1 1 0; min-width: 0; height: calc(8px + 12 * var(--otc-u)); border-radius: 6px; background: var(--chip); color: var(--soft); font-size: calc(12 * var(--otc-u)); font-style: normal; font-weight: 700; line-height: calc(8px + 12 * var(--otc-u)); text-align: center; overflow: hidden; }
.otc-strip i[data-open="true"] { background: transparent; color: var(--muted); font-weight: 500; line-height: calc(6px + 12 * var(--otc-u)); border: 1px dashed var(--strong-line); }
.otc-strip i:empty { height: 8px; }
/* Each tag as wide as its letters need (SFLX is the widest), sharing what is left; too
   narrow for one row (a 320 px phone): two rows, never cut letters. */
.otc-strip:not(:has(i:empty)) { flex-wrap: wrap; }
.otc-strip i:not(:empty) { flex: 1 1 auto; min-width: calc(27 * var(--otc-u)); max-width: calc(52 * var(--otc-u)); padding: 0 2px; }
.otc-strip i[data-pos="QB"] { background: var(--qb-bg); color: var(--qb); }
.otc-strip i[data-pos="RB"] { background: var(--rb-bg); color: var(--rb); }
.otc-strip i[data-pos="WR"] { background: var(--wr-bg); color: var(--wr); }
.otc-strip i[data-pos="TE"] { background: var(--te-bg); color: var(--te); }
.otc-strip i[data-pos="K"] { background: var(--k-bg); color: var(--k); }
.otc-strip i[data-pos="DEF"] { background: var(--def-bg); color: var(--def); }
.otc-body[hidden] { display: none; }
.otc-sheet { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 12px 16px; display: flex; flex-direction: column; gap: 12px; background: var(--bg); }
.otc-sheet:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-sheet-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.otc-sheet-title { margin: 0; font-family: var(--ot-font-head, inherit); font-size: calc(20 * var(--otc-u)); font-weight: 700; line-height: 1.2; color: var(--text); }
.otc-sheet-sub { margin: 4px 0 0; font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--soft); }
.otc-sheet-note { margin: 0; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-sheet-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-sheet-row { display: grid; grid-template-columns: 52px 28px minmax(0, 1fr) auto; gap: 10px; align-items: center; min-height: 44px; padding: 4px 0; border-top: 1px solid var(--line-soft); font-size: calc(15 * var(--otc-u)); color: var(--text); }
.otc-sheet-row:first-child { border-top: 0; }
.otc-sheet-row[data-open="true"] { color: var(--muted); }
.otc-sheet-hole { width: 28px; height: 28px; border-radius: 50%; border: 1px dashed var(--strong-line); }
.otc-sheet-slot { font-size: calc(12 * var(--otc-u)); font-weight: 700; color: var(--muted); overflow-wrap: anywhere; }
.otc-sheet-player { min-width: 0; overflow-wrap: anywhere; font-weight: 600; line-height: 1.25; }
.otc-sheet-row[data-open="true"] .otc-sheet-player { font-weight: 500; }
.otc-sheet-pos { color: var(--muted); font-weight: 500; font-size: calc(13 * var(--otc-u)); }
.otc-sheet-bye { white-space: nowrap; }
.otc-sheet-pick { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-sheet-bench { margin: 0; font-size: calc(13 * var(--otc-u)); color: var(--muted); display: flex; gap: 8px; }
.otc-sheet-foot { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 4px; padding-top: 12px; border-top: 1px solid var(--line-soft); font-size: calc(13 * var(--otc-u)); color: var(--muted); overflow-wrap: anywhere; }
.otc-sheet-picker { display: flex; flex-direction: column; gap: 12px; }
.otc-yours { display: flex; flex-direction: column; gap: 12px; width: 100%; max-width: 640px; margin: 0 auto; }
.otc-yours-line { margin: -8px 0 0; font-size: calc(15 * var(--otc-u)); line-height: 1.4; color: var(--soft); }
.otc-sheet-club { display: block; color: var(--muted); font-weight: 500; font-size: calc(13 * var(--otc-u)); }
@media (forced-colors: active) { .otc-tab[aria-selected="true"], .otc-seg-btn[aria-checked="true"], .otc-find-btn[aria-pressed="true"] { background: Highlight; color: HighlightText; border-color: Highlight; forced-color-adjust: none; } }
.otc-select { height: 36px; max-width: 170px; border-radius: 10px; border: 1px solid var(--field); background: var(--raised); color: var(--text); padding: 0 8px; font-size: calc(13 * var(--otc-u)); }
.otc-whose { margin: 0; max-width: none; align-items: stretch; text-align: left; gap: 12px; padding: 20px 12px; }
.otc-whose > div:first-child { font-family: var(--ot-font-head, inherit); font-size: calc(24 * var(--otc-u)); font-weight: 700; line-height: 1.15; color: var(--text); }
.otc-picker { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, calc(150 * var(--otc-u))), 1fr)); gap: 8px; width: 100%; }
.otc-picker button { box-shadow: var(--card-shadow, none); min-height: 52px; border-radius: 10px; border: 0; background: var(--raised); color: var(--text); font-size: calc(15 * var(--otc-u)); font-weight: 600; text-align: left; padding: 0 16px; display: flex; gap: 12px; align-items: center; overflow: hidden; }
.otc-picker button:hover { background: var(--chip); }
.otc-picker .num { color: var(--faint); font-weight: 500; min-width: 18px; flex-shrink: 0; }

/* A computer's whole page: the advice in the middle, the person's team on the right and,
   when there is room, the teams picking before their turn on the left. Each column scrolls
   by itself, so the advice and the clock never leave the screen. */
.otc-rail { min-width: 0; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding: 12px 16px; scrollbar-width: thin; scrollbar-color: var(--line) transparent; }
.otc-rail:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-rail-head { display: flex; flex-direction: column; gap: 4px; }
.otc-rail-sub { margin: 0; font-size: calc(13 * var(--otc-u)); line-height: 1.35; color: var(--muted); }
.otc-rail-title { margin: 0; font-size: calc(15 * var(--otc-u)); font-weight: 700; line-height: 1.3; color: var(--soft); }
.otc-turns { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-turn { display: flex; flex-direction: column; gap: 4px; padding: 10px 0; border-top: 1px solid var(--line-soft); }
.otc-turn:first-child { border-top: 0; padding-top: 0; }
.otc-turn-top { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.otc-turn-name { min-width: 0; font-size: calc(15 * var(--otc-u)); font-weight: 650; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.otc-turn-pick { flex-shrink: 0; font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-turn-sub { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc-turn-sub b { margin-right: 8px; color: var(--accent-text); }
.otc-turns[data-after="true"] .otc-turn-name { color: var(--soft); font-weight: 600; }
/* The column's likely players (#2805): a picture, a name and a chance in line. */
.otc-turn { gap: 2px; padding: 8px 0; }
.otc-turn-sub { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 8px; }
.otc-turn-sub b { margin-right: 0; }
.otc-turn-likely { list-style: none; margin: 0; padding: 0; font-size: calc(14 * var(--otc-u)); }
.otc-turn-likely li { display: flex; align-items: center; gap: 8px; min-height: 28px; }
.otc-turn-at { flex: none; width: 2.6em; font-size: calc(12 * var(--otc-u)); color: var(--muted); }
.otc-turn-player { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.otc-turn-likely b { flex: none; min-width: 3em; text-align: right; }
/* Beside the column the Opponents tab has every team, in two columns. */
.otc-opps[data-column="true"] { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; }
.otc-opps[data-column="true"] .otc-opp { border-top: 1px solid var(--line-soft); }
.otc-opps[data-column="true"] .otc-opp:nth-child(-n + 2) { border-top: 0; }
.otc[data-rails="team"], .otc[data-rails="both"] { display: grid; grid-template-rows: auto auto minmax(0, 1fr); column-gap: 12px; padding: 0 12px 12px; }
.otc[data-rails="team"] { grid-template-columns: minmax(0, 1fr) 320px; grid-template-areas: "head head" "clock clock" "main team"; }
.otc[data-rails="both"] { grid-template-columns: 280px minmax(0, 1fr) 320px; grid-template-areas: "head head head" "clock clock clock" "turns main team"; }
.otc[data-rails="team"] > .otc-head, .otc[data-rails="both"] > .otc-head { grid-area: head; padding-left: 4px; padding-right: 4px; }
.otc[data-rails="team"] > .otc-clock, .otc[data-rails="both"] > .otc-clock { grid-area: clock; margin: 0; }
.otc[data-rails="team"] > .otc-main, .otc[data-rails="both"] > .otc-main { grid-area: main; }
.otc-rail-team { grid-area: team; } .otc-rail-turns { grid-area: turns; }
.otc[data-rails="team"] > .otc-rail, .otc[data-rails="both"] > .otc-rail { box-shadow: var(--card-shadow, none); margin-top: 12px; border-radius: 14px; background: var(--raised); }

.otc-grade { flex-shrink: 0; min-width: 40px; height: 32px; padding: 0 8px; border-radius: 10px; display: inline-flex; align-items: center; justify-content: center; font-weight: 700; font-size: calc(20 * var(--otc-u)); line-height: 1; background: var(--chip); color: var(--text); }
.otc-grade[data-size="big"] { min-width: 72px; height: 72px; border-radius: 14px; font-size: calc(40 * var(--otc-u)); }
.otc-grade[data-tone="a"] { background: var(--rb-bg); color: var(--rb); }
.otc-grade[data-tone="b"] { background: var(--wr-bg); color: var(--grade-b); }
.otc-grade[data-tone="c"] { background: var(--def-bg); color: var(--def); }
.otc-grade[data-tone="d"] { background: var(--grade-d-bg); color: var(--grade-d); }
.otc-report-mine .otc-report-share { padding: 0; }
.otc-report-mine { box-shadow: var(--card-shadow, none); padding: 16px; border-radius: 14px; background: linear-gradient(100deg, var(--accent-bg), var(--raised) 55%); display: flex; flex-direction: column; gap: 16px; }
.otc-report-mine-top { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; }
/* Your grade is the report's one big figure, on a wash of its own color. */
.otc-report-mine { --g: var(--accent); background: radial-gradient(130% 80% at 0 0, color-mix(in srgb, var(--g) var(--pick-wash, 30%), transparent), transparent 62%), var(--raised); box-shadow: inset 0 var(--pick-edge, 0px) 0 var(--g), var(--card-shadow, 0 0 0 0 transparent); }
.otc-report-mine:has(.otc-grade[data-tone="a"]) { --g: var(--rb); }
.otc-report-mine:has(.otc-grade[data-tone="b"]) { --g: var(--grade-b); }
.otc-report-mine:has(.otc-grade[data-tone="c"]) { --g: var(--def); }
.otc-report-mine:has(.otc-grade[data-tone="d"]) { --g: var(--grade-d); }
.otc-report-mine .otc-grade[data-size="big"] { min-width: calc(24px + 80 * var(--otc-u)); height: calc(24px + 80 * var(--otc-u)); font-size: calc(80 * var(--otc-u)); }
.otc-report-mine .otc-report-mine-name { font-size: calc(32 * var(--otc-u)); line-height: 1; }
.otc-report-mine .otc-odds-grid { grid-template-columns: 1fr 1fr; gap: 12px 16px; padding-top: 12px; border-top: 1px solid color-mix(in srgb, var(--text) 14%, transparent); }
.otc-report-mine .otc-odds-grid dd { font-size: min(calc(32 * var(--otc-u)), 11vw); line-height: 1; }
.otc-report-mine .otc-odds-grid dt { color: var(--soft); }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-report-mine { padding: 24px; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-report-mine .otc-odds-grid { grid-template-columns: repeat(4, auto); justify-content: space-between; }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-report-mine .otc-grade[data-size="big"] { min-width: calc(32px + 96 * var(--otc-u)); height: calc(32px + 96 * var(--otc-u)); font-size: calc(96 * var(--otc-u)); }
.otc:is([data-rails="team"], [data-rails="both"]) .otc-report-mine :is(.otc-report-mine-name, .otc-odds-grid dd) { font-size: calc(40 * var(--otc-u)); }
.otc-report-mine-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1 1 min(100%, calc((var(--otc-u) - 1px) * 600)); }
.otc-report-mine-name { font-family: var(--ot-font-head, inherit); font-weight: 700; font-size: calc(24 * var(--otc-u)); line-height: 1.1; overflow-wrap: anywhere; }
.otc-report-mine-sub { font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-report-how .otc-notes { padding: 4px 0 8px; gap: 8px; color: var(--muted); }
.otc-report-details { display: flex; flex-direction: column; gap: 12px; }
.otc-report-team .otc-report-details { padding: 4px 4px 16px; }
.otc-report-line { margin: 0; font-size: calc(13 * var(--otc-u)); color: var(--soft); overflow-wrap: anywhere; }
.otc-odds-grid { margin: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(68px, 1fr)); gap: 12px; }
.otc-odds-grid div { display: flex; flex-direction: column-reverse; justify-content: flex-end; gap: 2px; }
.otc-odds-grid dt { font-size: calc(13 * var(--otc-u)); line-height: 1.25; color: var(--muted); }
.otc-odds-grid dd { margin: 0; font-family: var(--ot-font-head, inherit); font-weight: 700; font-size: calc(24 * var(--otc-u)); line-height: 1.1; white-space: nowrap; }
.otc-lineup { width: 100%; border-collapse: collapse; font-size: calc(15 * var(--otc-u)); }
.otc-lineup th, .otc-lineup td { padding: 6px 0; text-align: left; vertical-align: middle; border-top: 1px solid var(--line-soft); }
.otc-lineup tbody th { width: calc(26px + 26 * var(--otc-u)); padding-right: 8px; font-size: min(calc(12 * var(--otc-u)), 6vw); overflow-wrap: anywhere; }
.otc-lineup td.num { padding-left: 10px; text-align: right; white-space: nowrap; }
.otc-lineup td.num b { font-weight: 700; }
.otc-lineup td.num span { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
/* On one line each; with large text on two, which leaves room for his name. */
.otc-lineup td.num b { display: block; width: max-content; max-width: clamp(4em, calc((1.4px - var(--otc-u)) * 9999), 999px); margin-left: auto; white-space: normal; }
.otc-lineup td.num span { display: block; width: max-content; max-width: clamp(4em, calc((1.4px - var(--otc-u)) * 9999), 999px); margin-left: auto; white-space: normal; }
.otc-lineup-who { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; min-width: 0; } .otc-lineup-who .otc-sheet-hole { flex: none; }
.otc-lineup-words { display: flex; flex-direction: column; gap: 1px; min-width: 0; flex: 1 1 min(100%, calc((var(--otc-u) - 1px) * 600)); }
.otc-lineup-name { font-size: min(1em, 6.6vw); font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.otc-lineup-sub { display: flex; flex-wrap: wrap; gap: 0 8px; font-size: calc(13 * var(--otc-u)); line-height: 1.3; color: var(--muted); }
.otc-lineup td.num i { display: block; font-style: normal; font-weight: 700; font-size: calc(13 * var(--otc-u)); line-height: 1.3; } .otc-lineup td.num [data-tone="strong"] { color: var(--good); } .otc-lineup td.num [data-tone="weak"] { color: var(--low); }
/* On a wide card a name must not sit far from its number. */
.otc-lineup, .otc-report-picks { max-width: 640px; }
.otc-report-picks { list-style: none; margin: 0; padding: 0; }
.otc-report-picks li { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px solid var(--line-soft); font-size: calc(15 * var(--otc-u)); }
.otc-report-paid { margin-left: auto; text-wrap: balance; text-align: right; font-size: calc(13 * var(--otc-u)); color: var(--soft); }
.otc-report-head { display: flex; justify-content: space-between; align-items: baseline; padding: 0 4px 8px; }
.otc-report-head > :first-child { font-size: calc(15 * var(--otc-u)); font-weight: 700; color: var(--soft); }
.otc-report-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-report-team { border-top: 1px solid var(--line-soft); }
.otc-report-team[data-mine="true"] .otc-report-row { background: var(--accent-bg); }
.otc-report-row { width: 100%; min-height: 52px; display: grid; grid-template-columns: calc(8px + 14 * var(--otc-u)) auto 1fr auto; gap: 12px; align-items: center; padding: 8px 4px; border-radius: 6px; border: 0; background: transparent; text-align: left; }
/* Large text: the team's name takes the whole line, its number stands under it. */
.otc-report-list { container-type: inline-size; }
@container (max-width: 16em) {
  .otc-report-row > :is(.otc-report-rank, .otc-grade) { grid-row: 1 / 3; }
  .otc-report-row > .otc-report-name { grid-column: 3 / -1; flex-wrap: wrap; }
  .otc-report-row > .otc-report-stat { grid-area: 2 / 3; }
}
.otc-report-row:hover .otc-report-name { text-decoration: underline; text-underline-offset: 3px; }
.otc-report-rank { font-size: calc(13 * var(--otc-u)); color: var(--muted); font-weight: 600; text-align: right; }
.otc-report-name { display: flex; gap: 8px; align-items: center; min-width: 0; overflow-wrap: anywhere; font-weight: 650; }
.otc-report-stat { font-family: var(--ot-font-head, inherit); font-size: calc(20 * var(--otc-u)); font-weight: 700; color: var(--text); }
.otc-report-share { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; padding: 0 4px; }
.otc-report-share > .otc-card-share { flex: 1 1 100%; }
.otc-report-said { font-size: calc(13 * var(--otc-u)); color: var(--muted); }
.otc a.otc-btn[data-primary="true"] { color: var(--bg); }
.otc-report { container-type: inline-size; }
.otc-report-cols, .otc-report-league { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
/* A laptop: the person's team on the left, the league beside it, the lists under both. */
@container (min-width: 900px) {
  .otc-report-cols[data-mine] { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; align-items: start; }
  .otc-report-cols[data-mine] > .otc-report-mine { grid-area: 1 / 1; }
  .otc-report-cols[data-mine] > .otc-report-league { grid-area: 1 / 2; }
  .otc-report-cols[data-mine] > * { grid-column: 1 / -1; }
  .otc-report-cols[data-mine] .otc-lineup { max-width: none; }
  .otc-report-cols[data-mine] .otc-lineup td.num { white-space: nowrap; }
  .otc-report-cols[data-mine] .otc-lineup td.num :is(b, span, i) { display: inline-block; width: auto; margin-left: 4px; vertical-align: baseline; }
  /* One width each in every row, so that the places stand in one column inside the card. */
  .otc-report-cols[data-mine] .otc-lineup td.num span { width: 5.1em; text-align: left; }
  .otc-report-cols[data-mine] .otc-lineup td.num i { width: 3.4em; }
  /* Tighter, so that the whole starting lineup is on a laptop's first screen. */
  .otc-report-cols[data-mine] > .otc-report-mine { padding: 12px 16px; gap: 8px; }
  .otc-report-cols[data-mine] .otc-report-details { gap: 8px; }
  .otc-report-cols[data-mine] .otc-report-mine .otc-grade[data-size="big"] { min-width: calc(24px + 56 * var(--otc-u)); height: calc(24px + 48 * var(--otc-u)); font-size: calc(56 * var(--otc-u)); }
  .otc-report-cols[data-mine] .otc-report-mine .otc-odds-grid { padding-top: 8px; }
  .otc-report-cols[data-mine] .otc-report-mine .otc-odds-grid dd { font-size: calc(32 * var(--otc-u)); }
  .otc-report-cols[data-mine] .otc-lineup :is(th, td) { padding-block: 3px; }
}
/* The same at the usual text size (900px in em): none of the three may break, or the column is
   made too narrow for them and "Strong" runs past the card's edge. */
@container (min-width: 56.25em) { .otc-report-cols[data-mine] .otc-lineup td.num :is(b, span) { white-space: nowrap; } }

/* A short window (a laptop with the browser zoomed to 150-200% is 325-430 px high in
   CSS pixels): header, clock, tabs and footer would leave the best pick a strip, or
   none. So the panel scrolls as one, the clock stays on screen in one compact line,
   and the padding shrinks. Placed before the touch rules, so a finger still gets its
   bigger targets. The panel's floating size at 480 px and above is untouched. The phone
   page held sideways (dashboard/styles.ts) gets the pinned clock too, though there the
   page scrolls, not .otc. */
@media (max-height: 479px) {
  .otc { overflow-y: auto; scroll-padding-top: 52px; scrollbar-width: thin; scrollbar-color: var(--line) transparent; }
  .otc-head { padding: 6px 12px; }
  .otc-tabs { padding-top: 8px; }
  .otc-tab { height: calc(30 * var(--otc-u)); }
  .otc-main { flex: 1 0 auto; }
  .otc-body { flex: 1 0 auto; overflow: visible; -webkit-mask-image: none; mask-image: none; }
  .otc-sheet { flex: 1 0 auto; overflow: visible; }
  .otc-clock { position: sticky; top: 0; z-index: 4; min-height: 0; padding: 6px 12px; border-radius: 10px; box-shadow: 0 6px 0 var(--bg); }
  .otc-clock[data-mode="mine"] { animation: none; }
  .otc-clock-head, .otc-clock[data-mode="mine"] .otc-clock-head { font-size: calc(15 * var(--otc-u)); }
  .otc-clock-sub { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .otc-now { flex-direction: row; justify-content: flex-start; align-items: center; gap: 8px; }
  .otc-now-name { min-width: 0; font-size: calc(15 * var(--otc-u)); }
  .otc-now-facts { flex-wrap: nowrap; }
  .otc-clock-money b { font-size: calc(20 * var(--otc-u)); } .otc-clock-money span { display: none; }
  .otc-clock-time, .otc-clock[data-mode="mine"] .otc-clock-time { font-size: calc(20 * var(--otc-u)); padding-top: 2px; padding-bottom: 2px; }
}

/* Fingers need bigger targets than a mouse does. */
@media (pointer: coarse) {
  .otc button, .otc select { -webkit-tap-highlight-color: transparent; }
  .otc-tab { height: calc(44 * var(--otc-u)); }
  .otc-btn, .otc-select { height: 44px; }
  .otc-find-btn { height: 40px; }
  .otc-find-open { height: 40px; }
  .otc-star { width: 44px; height: 44px; margin: 0 -10px 0 -8px; }
  .otc-icon-btn { width: 44px; height: 44px; }
  .otc-seg-btn { height: 40px; }
  .otc-opp-who { height: 40px; margin: -6px 0; }
  .otc-why summary { line-height: 40px; }
  .otc-why { margin-top: -4px; margin-bottom: -8px; }
  .otc-why[data-named="true"] { margin-top: 0; padding-top: 0; }
  .otc-news summary { line-height: 40px; }
  .otc-finding-links a { min-height: 40px; }
  button.otc-foot { padding-bottom: max(10px, env(safe-area-inset-bottom)); }
}

/* A phone: the four chances two by two, as "1st–6th" does not fit a quarter of the card. */
@media (max-width: 430px) { .otc-odds-grid { grid-template-columns: 1fr 1fr; } }
/* A small phone, or one held sideways: the bell alone, so the wait stays whole. */
@media (max-width: 379px), (max-height: 479px) { .otc-tell summary span { display: none; } }
/* The narrowest phones: nothing pushed off the edge, no name broken inside a word. */
@media (max-width: 359px) {
  .otc-head { padding-left: 12px; padding-right: 12px; gap: 8px; }
  .otc-brand { font-size: calc(18 * var(--otc-u)); }
  .otc-head-right { gap: 8px; }
  .otc-status { white-space: nowrap; }
  .otc-head:has(.otc-dot:not([data-tone="live"])) .otc-brand { gap: 0; font-size: 0; }
  .otc-head:has(.otc-dot:not([data-tone="live"])) .otc-brand[data-league] { min-width: 0; }
  .otc-icon-btn { flex: none; }
  .otc-tab { font-size: calc(13 * var(--otc-u)); padding: 0 2px; white-space: nowrap; }
  .otc-lineup, .otc-report-picks li { font-size: calc(14 * var(--otc-u)); } .otc-lineup tbody th { width: calc(20px + 26 * var(--otc-u)); padding-right: 4px; } .otc-lineup td.num { padding-left: 6px; font-size: calc(13 * var(--otc-u)); } .otc-lineup-who { gap: 8px; }
  .otc-best { gap: 8px; }
  .otc-best .op-l { --d: 48px; }
  .otc-best-name { font-size: calc(20 * var(--otc-u)); }
}

.otc-pill { all: initial; display: inline-flex; align-items: center; gap: 8px; height: 40px; padding: 0 14px 0 12px; border-radius: 20px; background: var(--bg); color: var(--text); border: 1px solid var(--line); box-shadow: 0 8px 24px var(--shadow); font: 600 calc(13 * var(--otc-u))/1 system-ui, sans-serif; cursor: pointer; font-variant-numeric: tabular-nums; }
.otc-pill > span { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-pill svg { color: var(--accent-text); }
.otc-pill[data-mode="mine"] { background: var(--accent-bg); border-color: var(--accent-mark); color: var(--accent-text); }
.otc-pill:focus-visible { outline: 2px solid var(--link); outline-offset: 2px; }
@media (prefers-color-scheme: light) { .otc:not([data-theme="dark"]), .otc-pill:not([data-theme="dark"]) { color-scheme: light; --bg: #f5efe3; --raised: #fffdf9; --row: #fbf5ea; --line: #e8dac5; --field: #8f7457; --line-soft: #eee2cf; --text: #2a1911; --soft: #443228; --muted: #66513f; --faint: #6d5746; --accent: #ffb224; --accent-text: #784600; --accent-mark: #ba6c00; --accent-bg: #ffe7b8; --accent-line: #e5b45a; --good: #0d6540; --mid: #784600; --low: #a03a0c; --link: #1a55a8; --chip: #eedfc7; --live: #0e7a50; --notice-bg: #fdeee4; --notice-line: #e9b797; --notice-text: #7a2e0c; --clock-sub: #4d3c1c; --qb-bg: #fbe3ea; --qb: #a3123f; --rb-bg: #dcf1e5; --rb: #0b6b40; --wr-bg: #dfebf7; --wr: #0a5a94; --te-bg: #fbe8d3; --te: #8a4b00; --k-bg: #ede4fa; --k: #6a35ad; --def-bg: #eceff2; --def: #4a5560; --grade-b: #0a5a94; --grade-d-bg: #fde3d8; --grade-d: #8f2f0e; --bad: #ad231b; --bad-bg: #fde7e0; --news-bg: #fff3d1; --news-line: #e0c070; --major-bg: #fdeee4; --major-line: #e9b797; --sleeper: #0b6663; --sleeper-bg: #dff3f1; --watch: #6a35ad; --watch-bg: #efe6fa; --chip-2: #eedfc7; --card-line: #e8dac5; --strong-line: #8f7457; --shadow: rgba(60,40,20,0.25); --ot-mark-starter: #d98a00; --ot-mark-backup: #2a1911; --pick-wash: 16%; --pick-edge: 3px; --card-shadow: 0 0 0 1px rgba(94,58,22,0.08), 0 1px 2px rgba(94,58,22,0.08), 0 10px 24px -12px rgba(94,58,22,0.22); } }
.otc[data-theme="light"], .otc-pill[data-theme="light"] { color-scheme: light; --bg: #f5efe3; --raised: #fffdf9; --row: #fbf5ea; --line: #e8dac5; --field: #8f7457; --line-soft: #eee2cf; --text: #2a1911; --soft: #443228; --muted: #66513f; --faint: #6d5746; --accent: #ffb224; --accent-text: #784600; --accent-mark: #ba6c00; --accent-bg: #ffe7b8; --accent-line: #e5b45a; --good: #0d6540; --mid: #784600; --low: #a03a0c; --link: #1a55a8; --chip: #eedfc7; --live: #0e7a50; --notice-bg: #fdeee4; --notice-line: #e9b797; --notice-text: #7a2e0c; --clock-sub: #4d3c1c; --qb-bg: #fbe3ea; --qb: #a3123f; --rb-bg: #dcf1e5; --rb: #0b6b40; --wr-bg: #dfebf7; --wr: #0a5a94; --te-bg: #fbe8d3; --te: #8a4b00; --k-bg: #ede4fa; --k: #6a35ad; --def-bg: #eceff2; --def: #4a5560; --grade-b: #0a5a94; --grade-d-bg: #fde3d8; --grade-d: #8f2f0e; --bad: #ad231b; --bad-bg: #fde7e0; --news-bg: #fff3d1; --news-line: #e0c070; --major-bg: #fdeee4; --major-line: #e9b797; --sleeper: #0b6663; --sleeper-bg: #dff3f1; --watch: #6a35ad; --watch-bg: #efe6fa; --chip-2: #eedfc7; --card-line: #e8dac5; --strong-line: #8f7457; --shadow: rgba(60,40,20,0.25); --ot-mark-starter: #d98a00; --ot-mark-backup: #2a1911; --pick-wash: 16%; --pick-edge: 3px; --card-shadow: 0 0 0 1px rgba(94,58,22,0.08), 0 1px 2px rgba(94,58,22,0.08), 0 10px 24px -12px rgba(94,58,22,0.22); }
${PLAYER_PIC_CSS}
${LEFT_CSS}`;
