/**
 * The panel's whole stylesheet, as a string: the extension puts it inside a shadow
 * root (so the draft page's styles can't reach the panel, nor the panel's the page),
 * the dashboard and the demo page put it in a <style> tag.
 *
 * Everything hangs off `.otc`, sizes are in px (a host page's root font size must not
 * resize the panel), and `all: initial` on the root stops inherited page styles.
 */
import { PLAYER_PIC_CSS } from "./player-pic.styles";

export const PANEL_CSS = `
.otc, .otc-pill {
  color-scheme: dark;
  --bg: #1f1512; --raised: #2b1f1a; --row: #251a16; --line: #443229; --line-soft: #382a23;
  --text: #f8f1e6; --soft: #d9cbb9; --muted: #c0ae9b; --faint: #b09d8a;
  --accent: #ffb224; --accent-bg: #3a2710; --accent-line: #6e4f14;
  --good: #7fe0a8; --mid: #ffcb52; --low: #ff8a5c; --link: #9cc4ff; --accent-text: #ffb224; --accent-mark: #ffb224;
  --chip: #3d2d25; --live: #3dd6a3; --notice-bg: #2a1c14; --notice-line: #5a3420; --notice-text: #ffd0b8; --clock-sub: #e2d6bc; --qb-bg: #4a1d3a; --qb: #ff9bd0; --rb-bg: #123d30; --rb: #7fe0a8; --wr-bg: #16305a; --wr: #9cc4ff; --te-bg: #4a2e12; --te: #ffb37a; --k-bg: #3a2f57; --k: #c9b6ff; --def-bg: #3b3320; --def: #e6d28a; --grade-b: #a9cbff; --grade-d-bg: #4a2016; --grade-d: #ffb59a; --bad: #ff9484; --bad-bg: #2e1614; --news-bg: #2a2410; --news-line: #5c4d12; --major-bg: #2c1913; --major-line: #6b3220; --sleeper: #7fe3e0; --sleeper-bg: #0f2627; --watch: #c89bff; --watch-bg: #231a33; --chip-2: #382a23; --card-line: #4a382f; --strong-line: #8a7362; --shadow: rgba(0,0,0,0.45);
}
.otc {
  all: initial;
  display: flex; flex-direction: column; box-sizing: border-box;
  width: 100%; height: 100%; min-height: 0; overflow: hidden;
  background: var(--bg); color: var(--text);
  font: 400 14px/1.35 Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  -webkit-font-smoothing: antialiased; text-align: left;
}
@media (prefers-contrast: more) { .otc { --muted: var(--soft); --faint: var(--soft); --line: var(--strong-line); --line-soft: var(--strong-line); } }
.otc *, .otc *::before, .otc *::after { box-sizing: border-box; }
.otc button, .otc select { font: inherit; color: inherit; }
.otc button { cursor: pointer; }
.otc button:focus-visible, .otc select:focus-visible, .otc a:focus-visible {
  outline: 2px solid var(--link); outline-offset: 2px;
}
.otc a { color: var(--link); }
.otc .num { font-variant-numeric: tabular-nums; }
.otc-live { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.otc .otc-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.otc .display { font-family: "Space Grotesk", Inter, system-ui, sans-serif; letter-spacing: -0.01em; }

.otc-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 14px 16px 12px; flex-shrink: 0; }
.otc-brand { display: flex; align-items: center; gap: 9px; font-weight: 700; font-size: 17px; }
.otc-brand svg { color: var(--accent-text); }
.otc-head-right { display: flex; align-items: center; gap: 10px; }
.otc-status { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
.otc-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--faint); }
.otc-dot[data-tone="live"] { background: var(--live); }
.otc-dot[data-tone="busy"] { background: var(--mid); }
.otc-dot[data-tone="problem"] { background: var(--low); }
.otc-icon-btn { width: 28px; height: 28px; padding: 0; border-radius: 8px; border: 1px solid var(--line); background: var(--raised); color: var(--muted); display: flex; align-items: center; justify-content: center; }
.otc-icon-btn:hover { color: var(--text); }

.otc-clock { margin: 0 12px; padding: 12px 14px; border-radius: 12px; background: var(--raised); border: 1px solid var(--line); display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-shrink: 0; }
.otc-clock[data-mode="mine"] { background: var(--accent-bg); border-color: var(--accent-mark); animation: otc-your-turn 1.2s ease-out 2; }
@keyframes otc-your-turn { 0% { box-shadow: 0 0 0 0 rgba(255, 178, 36, 0.55); } 100% { box-shadow: 0 0 0 10px rgba(255, 178, 36, 0); } }
.otc-clock-text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.otc-clock-head { font-weight: 700; font-size: 17px; }
.otc-clock[data-mode="mine"] .otc-clock-head { font-size: 13px; font-weight: 800; letter-spacing: 0.06em; text-transform: uppercase; color: var(--accent-text); font-family: inherit; }
.otc-clock-sub { font-size: 12.5px; color: var(--muted); overflow-wrap: anywhere; }
.otc-clock[data-mode="mine"] .otc-clock-sub { font-size: 13px; color: var(--clock-sub); }
.otc-clock-time { font-weight: 700; font-size: 28px; line-height: 1; color: var(--soft); flex-shrink: 0; }
.otc-clock[data-mode="mine"] .otc-clock-time { font-size: 34px; color: var(--accent-text); }
.otc-clock-time[data-low="true"] { color: var(--low); }

.otc-notice { margin: 10px 12px 0; padding: 9px 12px; border-radius: 10px; background: var(--notice-bg); border: 1px solid var(--notice-line); color: var(--notice-text); font-size: 12.5px; display: flex; gap: 10px; align-items: center; justify-content: space-between; flex-shrink: 0; overflow-wrap: anywhere; }
.otc-notice[data-stacked="true"] { flex-wrap: wrap; }
.otc-notice[data-stacked="true"] > span { flex: 1 1 12em; min-width: 0; }
.otc-notice-extra { flex-basis: 100%; display: flex; gap: 8px; flex-wrap: wrap; }
.otc-report { margin: 14px 0 4px; text-align: center; }
.otc-linkbtn { border: 0; background: none; padding: 0 8px; min-height: 32px; color: var(--faint); font: inherit; font-size: 12px; text-decoration: underline; cursor: pointer; }
.otc-linkbtn:hover { color: var(--text); }
.otc-notice[data-kind="info"] { background: var(--raised); border-color: var(--line); color: var(--soft); }
.otc-btn { height: 30px; padding: 0 12px; border-radius: 8px; border: 1px solid var(--line); background: var(--raised); color: var(--text); font-size: 12.5px; font-weight: 600; flex-shrink: 0; }
.otc-btn:hover { border-color: var(--faint); }
.otc-btn[data-primary="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }

.otc-tabs { display: flex; gap: 4px; padding: 12px 12px 0; flex-shrink: 0; }
.otc-tab { flex: 1 1 0; height: 34px; border-radius: 9px; border: 1px solid var(--line); background: var(--raised); color: var(--soft); font-size: 13px; font-weight: 600; }
.otc-tab[aria-selected="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }

.otc-body:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-body { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 12px; scrollbar-width: thin; scrollbar-color: var(--line) transparent; }
.otc-fade { display: flex; flex-direction: column; gap: 12px; }
.otc-empty { margin: auto; max-width: 290px; text-align: center; color: var(--soft); font-size: 14px; line-height: 1.45; display: flex; flex-direction: column; gap: 14px; align-items: center; padding: 24px 0; overflow-wrap: anywhere; }
.otc-empty-mark { width: 44px; height: 44px; border-radius: 12px; background: var(--raised); border: 1px solid var(--line); color: var(--muted); display: flex; align-items: center; justify-content: center; }
.otc-empty-text::first-letter { text-transform: uppercase; }
.otc-empty-actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; }
.otc-updating { position: sticky; top: 0; z-index: 1; box-shadow: 0 -12px 0 var(--bg), 0 12px 0 var(--bg); display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-radius: 10px; background: var(--raised); border: 1px solid var(--line); color: var(--soft); font-size: 12.5px; font-weight: 600; flex-shrink: 0; }
.otc-spinner[data-size="small"] { width: 13px; height: 13px; border-width: 2px; flex-shrink: 0; }
.otc-spinner { width: 22px; height: 22px; border-radius: 50%; border: 2.5px solid var(--line); border-top-color: var(--accent); animation: otc-spin 0.9s linear infinite; }
@keyframes otc-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .otc-spinner { animation-duration: 4s; } .otc-clock[data-mode="mine"] { animation: none; } }

.otc-label { font-size: 11px; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase; color: var(--faint); }
.otc-card { border-radius: 14px; background: var(--raised); border: 1px solid var(--card-line); padding: 14px; display: flex; flex-direction: column; gap: 11px; }
.otc-card-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 4px 8px; }
.otc-card-end { display: inline-flex; align-items: center; gap: 8px; }
.otc-card-top .otc-label { color: var(--muted); font-weight: 700; letter-spacing: 0.08em; }
.otc-tossup { margin: 0; align-self: flex-start; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--line); background: var(--bg); color: var(--soft); font-size: 12.5px; font-weight: 600; overflow-wrap: anywhere; }
.otc-was { margin: 0; font-size: 12.5px; color: var(--muted); }
.otc-card-role { font-size: 12px; color: var(--muted); }
.otc-plan-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.otc-plan-row { display: grid; grid-template-columns: 20px minmax(0, 1fr) 96px; gap: 10px; align-items: start; padding: 9px 10px; border-radius: 10px; }
.otc-plan-row[data-likely="true"] { background: var(--row); box-shadow: inset 3px 0 0 var(--accent); }
.otc-plan-odds { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; min-height: 35px; justify-content: center; }
.otc-plan-odds .otc-chance { width: 100%; }
.otc-plan-row[data-apart="true"] { margin-top: 8px; }
.otc-plan-apart { grid-column: 1 / -1; font-size: 12px; color: var(--muted); }
.otc-plan-note { margin: 8px 2px 2px; font-size: 12px; line-height: 1.4; color: var(--muted); }
.otc-plan-flag { font-size: 11px; font-weight: 700; color: var(--accent-text); }
.otc-gone { margin: 0; font-size: 12px; font-weight: 600; color: var(--mid); }
.otc-card[data-mine="true"] { border-color: var(--accent-line); box-shadow: inset 3px 0 0 var(--accent); }
.otc-card[data-mine="true"] .otc-card-top .otc-label { color: var(--accent-text); }
.otc-best { display: flex; align-items: center; gap: 11px; }
.otc-best-name { font-weight: 700; font-size: 21px; overflow-wrap: anywhere; }
.otc-best-meta { font-size: 12.5px; color: var(--muted); }
.otc-best-main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.otc-best-value { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; flex-shrink: 0; }
.otc-best-value b { font-weight: 700; font-size: 21px; color: var(--live); }
.otc-best-value span { font-size: 11px; color: var(--muted); }
.otc-reasons { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 7px; font-size: 13px; line-height: 1.4; color: var(--soft); }
.otc-reasons li { display: flex; gap: 8px; overflow-wrap: anywhere; }
.otc-reasons li::before { content: ""; flex-shrink: 0; width: 6px; height: 6px; margin-top: 6px; border-radius: 50%; background: var(--accent); }

.otc-pos { flex-shrink: 0; width: 30px; height: 20px; border-radius: 5px; font-size: 10.5px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; background: var(--chip); color: var(--soft); }
.otc-pos[data-size="big"] { width: 40px; height: 40px; border-radius: 10px; font-size: 13px; }
.otc-pos[data-pos="QB"] { background: var(--qb-bg); color: var(--qb); }
.otc-pos[data-pos="RB"] { background: var(--rb-bg); color: var(--rb); }
.otc-pos[data-pos="WR"] { background: var(--wr-bg); color: var(--wr); }
.otc-pos[data-pos="TE"] { background: var(--te-bg); color: var(--te); }
.otc-pos[data-pos="K"] { background: var(--k-bg); color: var(--k); }
.otc-pos[data-pos="DEF"] { background: var(--def-bg); color: var(--def); }

.otc-table { display: flex; flex-direction: column; gap: 2px; }
.otc-row, .otc-row-head { display: grid; gap: 10px; align-items: center; padding: 9px 10px; border-radius: 10px; }
.otc-row-head { padding: 0 10px 6px; white-space: nowrap; }
.otc-row:nth-child(even) { background: var(--row); }
.otc-table[data-cols="options"] .otc-row, .otc-table[data-cols="options"] .otc-row-head { grid-template-columns: 20px minmax(0, 1fr) 50px 96px; }
.otc-table[data-cols="options-plain"] .otc-row, .otc-table[data-cols="options-plain"] .otc-row-head { grid-template-columns: 20px minmax(0, 1fr) 50px; }
.otc-table[data-cols="odds"] .otc-row, .otc-table[data-cols="odds"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 34px 68px 68px; }
.otc-table[data-cols="odds-one"] .otc-row, .otc-table[data-cols="odds-one"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 40px 110px; }
.otc-table[data-cols="auction"] .otc-row, .otc-table[data-cols="auction"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 52px 66px; }
.otc-right { text-align: right; }
.otc-table[data-cols^="options"] .otc-row { align-items: start; }
.otc-table[data-cols^="options"] .otc-row > [role="cell"]:not(:nth-child(2)) { min-height: 35px; display: flex; align-items: center; }
.otc-table[data-cols^="options"] .otc-row > .otc-right { justify-content: flex-end; }
.otc-table[data-cols^="options"] .otc-row > [role="cell"] > .otc-chance { flex: 1 1 auto; }
.otc-money { font-size: 13.5px; font-weight: 600; color: var(--text); }
.otc-money[data-bargain="true"] { color: var(--good); }
.otc-row[data-letgo="true"] .otc-player-name, .otc-row[data-letgo="true"] .otc-money { color: var(--faint); }
.otc-row[data-letgo="true"] .otc-player-sub { color: var(--low); }
.otc-budget { display: flex; gap: 18px; flex-wrap: wrap; }
.otc-budget div { display: flex; flex-direction: column; gap: 2px; }
.otc-budget b { font-weight: 700; font-size: 21px; color: var(--accent-text); }
.otc-budget div + div b { color: var(--soft); }
.otc-budget span { font-size: 11px; color: var(--muted); }
.otc-heat { margin: 8px 0 0; font-size: 12px; color: var(--soft); }
.otc-dynasty { display: flex; flex-direction: column; gap: 3px; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--line); background: var(--row); margin-bottom: 10px; }
.otc-dynasty-title { font-size: 12.5px; font-weight: 600; color: var(--soft); }
.otc-dynasty-note { font-size: 12px; color: var(--muted); }
.otc-dynasty-line { font-size: 12px; color: var(--soft); }
.otc-block[data-verdict="bid"] { background: var(--accent-bg); border-color: var(--accent-line); }
.otc-block[data-verdict="bid"] .otc-card-top .otc-label { color: var(--accent-text); }
.otc-block .otc-card-role[data-low="true"] { color: var(--low); }
.otc-block-verdict { display: flex; flex-direction: column; gap: 2px; }
.otc-block-verdict b { font-weight: 700; font-size: 21px; color: var(--soft); }
.otc-block[data-verdict="bid"] .otc-block-verdict b { color: var(--accent-text); }
.otc-block[data-verdict="lead"] .otc-block-verdict b { color: var(--live); }
.otc-block-verdict span { font-size: 12.5px; color: var(--muted); overflow-wrap: anywhere; }
.otc-nominate { display: flex; flex-direction: column; gap: 8px; padding: 0 10px; }
.otc-rank { font-size: 12px; color: var(--faint); }
.otc-player { display: flex; align-items: center; gap: 8px; min-width: 0; }
.otc-player-text { min-width: 0; display: flex; flex-direction: column; }
.otc-sofar { font-size: 12px; font-weight: 600; color: var(--muted); }
.otc-name-line { display: flex; flex-wrap: wrap; align-items: center; column-gap: 6px; row-gap: 2px; min-width: 0; }
.otc-name-line > .otc-player-name, .otc-name-line > .otc-best-name { min-width: 0; }
.otc .otc-injury { position: relative; flex: none; margin: 0; font: inherit; font-size: 11px; font-weight: 700; line-height: 1.4; padding: 1px 6px; border-radius: 6px; border: 1px solid var(--bad); color: var(--bad); background: var(--bad-bg); cursor: pointer; }
.otc .otc-injury::after { content: ""; position: absolute; inset: -5px -3px; }
.otc .otc-injury[data-quiet="true"] { border-color: var(--line); color: var(--muted); background: transparent; font-weight: 600; }
.otc-injury-detail { flex-basis: 100%; font-size: 12px; line-height: 1.4; color: var(--soft); }
.otc-player-name { font-size: 14px; font-weight: 600; line-height: 1.3; overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.otc-player-sub { font-size: 11.5px; line-height: 1.35; color: var(--faint); overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.otc-behind { font-size: 13px; color: var(--soft); }
.otc-chance { display: flex; align-items: center; gap: 7px; }
.otc-bar { flex: 1 1 auto; height: 6px; border-radius: 3px; background: var(--chip); overflow: hidden; }
.otc-bar i { display: block; height: 100%; border-radius: 3px; }
.otc-chance b { width: 34px; text-align: right; font-size: 12.5px; font-weight: 600; }
.otc-chance[data-level="low"] i { background: var(--low); } .otc-chance[data-level="low"] b { color: var(--low); }
.otc-chance[data-level="mid"] i { background: var(--mid); } .otc-chance[data-level="mid"] b { color: var(--mid); }
.otc-chance[data-level="high"] i { background: var(--good); } .otc-chance[data-level="high"] b { color: var(--good); }
.otc-dash { color: var(--faint); font-size: 12.5px; text-align: right; }

.otc-notes { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--faint); padding: 0 10px; overflow-wrap: anywhere; }
.otc-more { align-self: center; }
.otc-finder { display: flex; flex-direction: column; gap: 6px; }
.otc-finder-top { display: flex; gap: 6px; align-items: center; }
.otc-find-open { display: inline-flex; align-items: center; gap: 5px; height: 26px; padding: 0 9px; border-radius: 8px; border: 1px solid var(--line); background: var(--raised); color: var(--soft); font-size: 12px; font-weight: 600; }
.otc-find-open[aria-expanded="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }
.otc-find-open:focus-visible { outline: 2px solid var(--accent-line, var(--wr)); outline-offset: 1px; }
.otc-find-input { flex: 1 1 auto; min-width: 0; height: 34px; padding: 0 10px; border-radius: 9px; border: 1px solid var(--line); background: var(--raised); color: var(--text); font-size: 16px; }
.otc-find-input::placeholder { color: var(--muted); }
.otc-find-input::-webkit-search-cancel-button { -webkit-appearance: none; appearance: none; }
.otc-find-input:focus-visible, .otc-find-btn:focus-visible { outline: 2px solid var(--accent-line, var(--wr)); outline-offset: 1px; }
.otc-find-pos { display: flex; flex-wrap: wrap; gap: 4px; }
.otc-find-btn { height: 30px; min-width: 40px; padding: 0 10px; border-radius: 8px; border: 1px solid var(--line); background: var(--raised); color: var(--soft); font-size: 12.5px; font-weight: 600; }
.otc-find-btn[aria-pressed="true"] { background: var(--text); color: var(--bg); border-color: var(--text); }
.otc-found-note { margin: 0; font-size: 12.5px; font-weight: 600; color: var(--mid); }
.otc-gonelist { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otc-gonelist li { display: flex; gap: 10px; align-items: center; justify-content: space-between; padding: 6px 8px; border-radius: 10px; background: var(--row); }
.otc-gone-by { font-size: 12.5px; font-weight: 600; color: var(--mid); text-align: right; overflow-wrap: anywhere; }

.otc-opp { border-radius: 12px; background: var(--raised); border: 1px solid var(--line); padding: 11px 12px; display: flex; flex-direction: column; gap: 8px; }
.otc-opp[data-clock="true"] { border-color: var(--accent-line); }
.otc-opp[data-after="true"] { background: var(--bg); border-color: var(--line-soft); }
.otc-opp[data-after="true"] .otc-opp-name { color: var(--soft); }
.otc-opp-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.otc-opp-name { font-size: 14px; font-weight: 600; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.otc-opp-pick { font-size: 12px; color: var(--muted); flex-shrink: 0; }
.otc-opp-sub { font-size: 12.5px; color: var(--muted); display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.otc-opp-habits { margin: 4px 0 0; padding: 0; list-style: none; font-size: 12.5px; color: var(--muted); }
.otc-opp-habits li::before { content: "• "; }
.otc-badge { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 6px; background: var(--chip); color: var(--soft); }
.otc-tag { display: inline-block; margin-left: 6px; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 999px; border: 1px solid currentColor; vertical-align: 1px; white-space: nowrap; }
.otc-tag[data-tag="target"] { color: var(--accent-text); background: var(--accent-bg); }
.otc-tag[data-tag="avoid"] { color: var(--bad); background: var(--bad-bg); }
.otc-tag[data-tag="sleeper"] { color: var(--sleeper); background: var(--sleeper-bg); }
.otc-tag[data-tag="watch"] { color: var(--watch); background: var(--watch-bg); }
.otc-tag[data-tag="note"] { color: var(--soft); background: var(--chip); }
.otc-badge[data-kind="clock"] { background: var(--accent-bg); color: var(--accent-text); }
.otc-seg { display: flex; gap: 2px; padding: 2px; border-radius: 8px; background: var(--bg); border: 1px solid var(--line-soft); }
.otc-seg[data-busy="true"] { opacity: 0.6; }
.otc-seg-btn { flex: 1 1 0; height: 24px; padding: 0 6px; border-radius: 6px; border: 0; background: transparent; color: var(--muted); font-size: 11.5px; font-weight: 600; white-space: nowrap; }
.otc-seg-btn:hover:not([aria-disabled="true"]) { color: var(--text); }
.otc-seg-btn[aria-checked="true"] { background: var(--chip); color: var(--text); }
.otc-seg-btn[aria-disabled="true"] { cursor: default; }
.otc-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.otc-chip { font-size: 12.5px; padding: 4px 8px; border-radius: 7px; background: var(--chip-2); color: var(--soft); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-chip b { font-weight: 600; color: var(--muted); margin-left: 2px; }
.otc-opp-likely { display: flex; flex-direction: column; gap: 5px; }
.otc-opp-at { font-size: 11.5px; color: var(--muted); }
.otc-divider { display: flex; align-items: center; gap: 10px; }
.otc-findings { margin: 2px 0 0; padding: 10px 0 0; list-style: none; display: flex; flex-direction: column; gap: 9px; border-top: 1px solid var(--line-soft); font-size: 12.5px; line-height: 1.4; }
.otc-findings li { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.otc-finding-head { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: baseline; color: var(--muted); }
.otc-finding-head b { color: var(--soft); font-weight: 600; }
.otc-finding-sure { color: var(--faint); font-size: 11.5px; }
.otc-finding-text { color: var(--soft); overflow-wrap: anywhere; }
.otc-finding-links { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 11.5px; }
.otc-finding-links a { display: inline-flex; align-items: center; min-height: 24px; color: var(--muted); text-decoration: underline; text-underline-offset: 2px; overflow-wrap: anywhere; }
.otc-why { margin-top: 4px; font-size: 12px; color: var(--muted); }
.otc-why summary { cursor: pointer; width: fit-content; display: list-item; line-height: 24px; }
.otc-why .otc-findings { border-top: none; padding-top: 6px; }
.otc-why[data-named="true"] { margin-top: 0; padding-top: 4px; border-top: 1px solid var(--line-soft); font-size: 12.5px; color: var(--soft); }
.otc-why[data-named="true"] summary { width: auto; }
.otc-news { margin-top: 4px; font-size: 12.5px; color: var(--soft); }
.otc-news summary { cursor: pointer; width: fit-content; list-style: none; line-height: 24px; }
.otc-news summary::-webkit-details-marker { display: none; }
.otc-news-badge { display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px; border-radius: 6px; font-size: 11.5px; font-weight: 700; letter-spacing: 0.02em; color: var(--mid); background: var(--news-bg); border: 1px solid var(--news-line); }
.otc-news-badge::before { content: "!"; font-weight: 800; }
.otc-news[data-major="true"] .otc-news-badge { color: var(--low); background: var(--major-bg); border-color: var(--major-line); }
.otc-news[open] { display: flex; flex-direction: column; gap: 4px; }
.otc-news-text { color: var(--soft); overflow-wrap: anywhere; line-height: 1.4; }
.otc-news-note { color: var(--faint); font-size: 11.5px; }
.otc-divider::before, .otc-divider::after { content: ""; flex: 1 1 0; height: 1px; background: var(--line-soft); }

button.otc-foot { all: unset; box-sizing: border-box; display: flex; justify-content: space-between; align-items: center; gap: 10px; min-height: 44px; padding: 8px 14px 8px 16px; border-top: 1px solid var(--line-soft); font-size: 12px; color: var(--muted); flex-shrink: 0; cursor: pointer; }
button.otc-foot:hover { background: var(--raised); }
button.otc-foot:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-foot-main { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.otc-foot-title { font-size: 13px; font-weight: 700; color: var(--soft); }
.otc-foot-text { min-width: 0; line-height: 1.35; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.otc-foot-arrow { color: var(--muted); font-size: 14px; flex-shrink: 0; }
.otc-body[hidden] { display: none; }
.otc-sheet { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; background: var(--bg); }
.otc-sheet:focus-visible { outline: 2px solid var(--link); outline-offset: -2px; }
.otc-sheet-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.otc-sheet-title { margin: 0; font-size: 15px; font-weight: 700; color: var(--text); }
.otc-sheet-sub { margin: 4px 0 0; font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted); }
.otc-sheet-note { margin: 0; font-size: 12.5px; color: var(--soft); }
.otc-sheet-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 3px; }
.otc-sheet-row { display: grid; grid-template-columns: 4.5em minmax(0, 1fr) auto; gap: 8px; align-items: baseline; padding: 6px 10px; border-radius: 8px; background: var(--row); font-size: 13.5px; color: var(--text); }
.otc-sheet-row[data-open="true"] { color: var(--muted); background: transparent; border: 1px dashed var(--line); }
.otc-sheet-slot { font-size: 12px; font-weight: 700; color: var(--muted); }
.otc-sheet-player { min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.otc-sheet-row[data-open="true"] .otc-sheet-player { font-weight: 500; }
.otc-sheet-pos { color: var(--muted); font-weight: 500; }
.otc-sheet-pick { font-size: 12px; color: var(--muted); }
.otc-sheet-bench { margin: 0; font-size: 13px; color: var(--muted); display: flex; gap: 8px; }
.otc-sheet-foot { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 4px; padding-top: 10px; border-top: 1px solid var(--line-soft); font-size: 12.5px; color: var(--muted); }
.otc-sheet-picker { display: flex; flex-direction: column; gap: 10px; }
.otc-select { height: 30px; max-width: 170px; border-radius: 8px; border: 1px solid var(--line); background: var(--raised); color: var(--text); padding: 0 8px; font-size: 12.5px; }
.otc-picker { display: flex; flex-direction: column; gap: 6px; width: 100%; }
.otc-picker button { height: 40px; border-radius: 10px; border: 1px solid var(--line); background: var(--raised); color: var(--text); font-size: 13.5px; font-weight: 600; text-align: left; padding: 0 12px; display: flex; gap: 10px; align-items: center; overflow: hidden; }
.otc-picker button:hover { border-color: var(--accent-mark); }
.otc-picker button span { color: var(--faint); font-weight: 500; width: 18px; flex-shrink: 0; }

.otc-grade { flex-shrink: 0; min-width: 34px; height: 26px; padding: 0 6px; border-radius: 7px; display: inline-flex; align-items: center; justify-content: center; font-weight: 700; font-size: 14px; background: var(--chip); color: var(--text); }
.otc-grade[data-size="big"] { min-width: 56px; height: 56px; border-radius: 14px; font-size: 26px; }
.otc-grade[data-tone="a"] { background: var(--rb-bg); color: var(--rb); }
.otc-grade[data-tone="b"] { background: var(--wr-bg); color: var(--grade-b); }
.otc-grade[data-tone="c"] { background: var(--def-bg); color: var(--def); }
.otc-grade[data-tone="d"] { background: var(--grade-d-bg); color: var(--grade-d); }
.otc-report-mine { padding: 12px; border-radius: 12px; background: var(--raised); border: 1px solid var(--accent-line); display: flex; flex-direction: column; gap: 10px; }
.otc-report-mine-top { display: flex; gap: 12px; align-items: center; }
.otc-report-mine-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otc-report-mine-name { font-weight: 700; font-size: 16px; overflow-wrap: anywhere; }
.otc-report-mine-sub { font-size: 12.5px; color: var(--soft); }
.otc-report-caveat { margin: 10px 0 0; padding-top: 10px; border-top: 1px solid var(--line-soft); font-size: 12px; line-height: 1.45; color: var(--soft); }
.otc-report-details { display: flex; flex-direction: column; gap: 8px; padding: 4px 2px 8px; }
.otc-report-line { margin: 0; font-size: 12.5px; color: var(--soft); overflow-wrap: anywhere; }
.otc-odds-grid { margin: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(70px, 1fr)); gap: 6px; }
.otc-odds-grid div { padding: 6px 8px; border-radius: 8px; background: var(--row); border: 1px solid var(--line-soft); }
.otc-odds-grid dt { font-size: 11px; color: var(--muted); }
.otc-odds-grid dd { margin: 2px 0 0; font-weight: 700; font-size: 15px; }
.otc-spots { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; }
.otc-spot b { font-weight: 700; }
.otc-spot[data-tone="strong"] b { color: var(--good); }
.otc-spot[data-tone="weak"] b { color: var(--low); }
.otc-lineup { width: 100%; border-collapse: collapse; font-size: 12.5px; }
.otc-lineup th, .otc-lineup td { padding: 5px 4px; text-align: left; border-bottom: 1px solid var(--line-soft); }
.otc-lineup thead th { font-size: 11px; font-weight: 600; color: var(--muted); }
.otc-lineup tbody th { font-weight: 600; overflow-wrap: anywhere; }
.otc-lineup td:nth-child(2) { overflow-wrap: anywhere; }
.otc-lineup td.num { white-space: nowrap; }
.otc-lineup tr[data-tone="strong"] th { color: var(--good); }
.otc-lineup tr[data-tone="weak"] th { color: var(--low); }
.otc-report-head { display: flex; justify-content: space-between; padding: 0 10px 6px; }
.otc-report-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.otc-report-team:nth-child(even) .otc-report-row { background: var(--row); }
.otc-report-team[data-mine="true"] .otc-report-row { border-color: var(--accent-line); }
.otc-report-row { width: 100%; display: grid; grid-template-columns: 22px auto 1fr auto; gap: 10px; align-items: center; padding: 8px 10px; border-radius: 10px; border: 1px solid transparent; background: transparent; text-align: left; }
.otc-report-row:hover { border-color: var(--line); }
.otc-report-rank { color: var(--muted); font-weight: 600; text-align: right; }
.otc-report-name { display: flex; gap: 6px; align-items: center; min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.otc-report-stat { font-weight: 700; color: var(--soft); }
.otc-report-share { display: flex; gap: 10px; align-items: center; padding: 0 2px; }
.otc-report-said { font-size: 12px; color: var(--muted); }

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
  .otc-tab { height: 30px; }
  .otc-body { flex: 1 0 auto; overflow: visible; }
  .otc-sheet { flex: 1 0 auto; overflow: visible; }
  .otc-clock { position: sticky; top: 0; z-index: 2; padding: 6px 12px; border-radius: 10px; box-shadow: 0 6px 0 var(--bg); }
  .otc-clock[data-mode="mine"] { animation: none; }
  .otc-clock-head, .otc-clock[data-mode="mine"] .otc-clock-head { font-size: 14px; }
  .otc-clock-sub { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .otc-clock-time, .otc-clock[data-mode="mine"] .otc-clock-time { font-size: 20px; }
}

/* Fingers need bigger targets than a mouse does. */
@media (pointer: coarse) {
  .otc button, .otc select { -webkit-tap-highlight-color: transparent; }
  .otc-tab { height: 44px; font-size: 14px; }
  .otc-btn, .otc-select { height: 44px; }
  .otc-linkbtn { min-height: 44px; }
  .otc-find-input { height: 44px; }
  .otc-find-btn { height: 40px; }
  .otc-find-open { height: 40px; }
  .otc-icon-btn { width: 44px; height: 44px; }
  .otc-picker button { height: 48px; }
  .otc-row { padding-top: 12px; padding-bottom: 12px; }
  .otc-seg-btn { height: 40px; }
  .otc-why summary { line-height: 40px; }
  .otc-news summary { line-height: 40px; }
  .otc-finding-links a { min-height: 40px; }
  .otc-foot { padding-bottom: max(9px, env(safe-area-inset-bottom)); }
  .otc-report-row { min-height: 48px; }
}

.otc-pill { all: initial; display: inline-flex; align-items: center; gap: 8px; height: 40px; padding: 0 14px 0 12px; border-radius: 20px; background: var(--bg); color: var(--text); border: 1px solid var(--line); box-shadow: 0 8px 24px var(--shadow); font: 600 13px/1 Inter, system-ui, sans-serif; cursor: pointer; font-variant-numeric: tabular-nums; }
.otc-pill > span { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otc-pill svg { color: var(--accent-text); }
.otc-pill[data-mode="mine"] { background: var(--accent-bg); border-color: var(--accent-mark); color: var(--accent-text); }
.otc-pill:focus-visible { outline: 2px solid var(--link); outline-offset: 2px; }
@media (prefers-color-scheme: light) { .otc:not([data-theme="dark"]), .otc-pill:not([data-theme="dark"]) { color-scheme: light; --bg: #f4f1ea; --raised: #ffffff; --row: #faf7f1; --line: #dcd4c6; --line-soft: #e6dfd2; --text: #1c1713; --soft: #3a322b; --muted: #5f5449; --faint: #675c50; --accent: #ffb224; --accent-text: #7a4d00; --accent-mark: #a86500; --accent-bg: #fff0cf; --accent-line: #e0b65c; --good: #0e6b43; --mid: #7a4d00; --low: #a03a0c; --link: #1a55a8; --chip: #ebe3d5; --live: #0e7a50; --notice-bg: #fdeee4; --notice-line: #e9b797; --notice-text: #7a2e0c; --clock-sub: #4d3c1c; --qb-bg: #fbe3ea; --qb: #a3123f; --rb-bg: #dcf1e5; --rb: #0b6b40; --wr-bg: #dfebf7; --wr: #0a5a94; --te-bg: #fbe8d3; --te: #8a4b00; --k-bg: #ede4fa; --k: #6a35ad; --def-bg: #eceff2; --def: #4a5560; --grade-b: #0a5a94; --grade-d-bg: #fde3d8; --grade-d: #8f2f0e; --bad: #b3261e; --bad-bg: #fde9e6; --news-bg: #fff3d1; --news-line: #e0c070; --major-bg: #fdeee4; --major-line: #e9b797; --sleeper: #0b6663; --sleeper-bg: #dff3f1; --watch: #6a35ad; --watch-bg: #efe6fa; --chip-2: #ebe3d5; --card-line: #dcd4c6; --strong-line: #8c7e6d; --shadow: rgba(60,40,20,0.25); --ot-mark-starter: #d98a00; --ot-mark-backup: #1c1713; } }
.otc[data-theme="light"], .otc-pill[data-theme="light"] { color-scheme: light; --bg: #f4f1ea; --raised: #ffffff; --row: #faf7f1; --line: #dcd4c6; --line-soft: #e6dfd2; --text: #1c1713; --soft: #3a322b; --muted: #5f5449; --faint: #675c50; --accent: #ffb224; --accent-text: #7a4d00; --accent-mark: #a86500; --accent-bg: #fff0cf; --accent-line: #e0b65c; --good: #0e6b43; --mid: #7a4d00; --low: #a03a0c; --link: #1a55a8; --chip: #ebe3d5; --live: #0e7a50; --notice-bg: #fdeee4; --notice-line: #e9b797; --notice-text: #7a2e0c; --clock-sub: #4d3c1c; --qb-bg: #fbe3ea; --qb: #a3123f; --rb-bg: #dcf1e5; --rb: #0b6b40; --wr-bg: #dfebf7; --wr: #0a5a94; --te-bg: #fbe8d3; --te: #8a4b00; --k-bg: #ede4fa; --k: #6a35ad; --def-bg: #eceff2; --def: #4a5560; --grade-b: #0a5a94; --grade-d-bg: #fde3d8; --grade-d: #8f2f0e; --bad: #b3261e; --bad-bg: #fde9e6; --news-bg: #fff3d1; --news-line: #e0c070; --major-bg: #fdeee4; --major-line: #e9b797; --sleeper: #0b6663; --sleeper-bg: #dff3f1; --watch: #6a35ad; --watch-bg: #efe6fa; --chip-2: #ebe3d5; --card-line: #dcd4c6; --strong-line: #8c7e6d; --shadow: rgba(60,40,20,0.25); --ot-mark-starter: #d98a00; --ot-mark-backup: #1c1713; }
${PLAYER_PIC_CSS}`;
