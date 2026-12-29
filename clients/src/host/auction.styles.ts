/** The auction's own styles: they come with its screens. */
export const AUCTION_CSS = `
.oth-block { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.oth-block h2 { margin: 0; }
.oth-block-who { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-4); }
.oth-block-who p { display: flex; flex: 1 1 0; flex-direction: column; min-width: 8em; margin: 0; }
.oth-block-who strong { font-family: var(--ot-font-head); font-size: var(--ot-text-title); overflow-wrap: anywhere; }
.oth-wrong { flex-basis: 100%; margin: 0; color: var(--ot-bad); font-weight: 600; }
/* The words stand over the box and its button, so a long team name can't part the two. */
.oth-price .oth-number { display: contents; }
.oth-price .oth-number span { flex-basis: 100%; margin-bottom: calc(-1 * var(--ot-space-2)); }
.oth-keep { align-self: flex-start; }
.oth-winners { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: var(--ot-space-1); list-style: none; margin: 0; padding: 0; }
.oth-winners button { display: flex; flex-direction: column; width: 100%; min-height: 48px; padding: var(--ot-space-1) var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); background: var(--ot-surface); color: var(--ot-text); font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
.oth-winners button[data-at] { border-color: var(--ot-accent-mark); box-shadow: 0 0 0 1px var(--ot-accent-mark); }
.oth-winners span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oth-money { margin: 0 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.oth-money strong { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-title); }
.oth-most { display: block; }
.oth-budget { display: flex; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.oth-budget input { width: 88px; min-height: 44px; }
.oth-sale { display: flex; gap: var(--ot-space-2); width: 100%; min-height: 44px; align-items: center; padding: 0; border: 0; border-bottom: 1px solid var(--ot-line); background: none; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.oth-team li:last-child .oth-sale { border-bottom: 0; }
.oth-sale .oth-sold { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.oth-tv-block { display: flex; flex: 1; align-items: center; gap: var(--ot-space-5); min-width: 0; }
.oth-tv-block .op-pic { --d: 128px; }
.oth-tv-block p { margin: 0; font-size: var(--ot-text-xl); color: var(--ot-muted); }
.oth-tv-block p.oth-tv-name { font-family: var(--ot-font-head); font-size: var(--ot-text-hero); font-weight: 700; line-height: 1.05; color: var(--ot-text); }
.oth-tv-last { flex: 0 1 auto; margin: 0; padding: 0; list-style: none; font-size: var(--ot-text-lg); }
.oth-trip { margin: 0; padding: var(--ot-space-2) var(--ot-space-4); border: 2px solid var(--ot-accent-mark); border-radius: var(--ot-radius-md); font-size: var(--ot-text-xl); }
.oth-tv-auction .oth-team { display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
.oth-tv-auction .oth-team h2 { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.oth-tv-auction .oth-money { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-2); }
.oth-tv-auction .oth-money strong { font-size: var(--ot-text-display); line-height: 1; }
.oth-tv-auction .oth-money span { font-size: var(--ot-text-base); white-space: nowrap; }
.oth-tv-auction .oth-team li { justify-content: space-between; }
.oth-tv-auction .oth-team li span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.oth-tv-auction .oth-team li b { width: auto; color: var(--ot-text); font-size: inherit; }
/* A short screen (a 720p TV) holds a full roster by closing everything up. */
@media (max-height: 900px) {
  .oth-tv-auction { gap: var(--ot-space-2); padding: var(--ot-space-2); }
  .oth-tv-auction .oth-teams { gap: var(--ot-space-2); }
  .oth-tv-auction .oth-team { padding: var(--ot-space-1) var(--ot-space-2); }
  .oth-tv-auction .oth-team h2 { margin: 0; line-height: 1.2; }
  .oth-tv-auction .oth-money { margin: 0; }
  .oth-tv-auction .oth-money strong { font-size: var(--ot-text-xl); }
  .oth-tv-auction .oth-money span { font-size: var(--ot-text-xs); }
  .oth-tv-auction .oth-team li { font-size: var(--ot-text-xs); line-height: 1.1; }
  .oth-tv-auction .oth-tv-block .op-pic { --d: 64px; }
  .oth-tv-auction .oth-tv-block p { font-size: var(--ot-text-base); }
  .oth-tv-auction .oth-tv-block p.oth-tv-name { font-size: var(--ot-text-title); }
  .oth-tv-auction .oth-tv-last { font-size: var(--ot-text-sm); line-height: 1.3; }
}
`;
