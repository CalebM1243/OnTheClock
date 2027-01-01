/** The bar over the sample league, and what a made-up league doesn't offer: passing it on
 * and switching leagues. */
export const SAMPLE_CSS = `
.otsm-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: var(--ot-space-2) var(--ot-space-3); border-bottom: 1px solid var(--ot-line); }
.otsm-bar p { margin: 0; font-weight: 600; }
.otw-copy, .otw-nfl, .otl-send, .otl-go, .ots-cardshare-open, a[href="/app/career/"], a[href^="/app/rankings/"], a[href^="/app/start/?"], a[href="/app/trade-check/"], a[href="/app/trade-chart/"], a[href="/app/steady/"], .otl-menu a[href="/app/all/"], [data-switch-league], .otl-headpick { display: none !important; }
`;
