/** The Season recap tab's own styles (after the league page's shared ones). One card
 * look for every award; the number says good (green) or bad (red), the rest is plain. */
export const RECAP_CSS = `
.otr-recap h2 { font-size: var(--ot-text-lg); margin: 0 0 var(--ot-space-3); }
.otr-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); }
.otr-award { --tone: var(--ot-text); display: flex; flex-direction: column; gap: var(--ot-space-1); padding: var(--ot-space-4); border-radius: var(--ot-radius-lg); border: 1px solid var(--ot-line); background: var(--ot-surface); border-top: 3px solid var(--tone-edge, var(--ot-line-strong)); }
.otr-title { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }
.otr-winner { font-size: var(--ot-text-lg); line-height: 1.2; color: var(--ot-text); }
.otr-stat { font-size: var(--ot-text-md); font-weight: 700; color: var(--tone); font-variant-numeric: tabular-nums; }
.otr-detail { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otr-gold { --tone: var(--ot-good); --tone-edge: var(--ot-accent); }
.otr-green { --tone: var(--ot-good); --tone-edge: var(--ot-gain); }
.otr-red { --tone: var(--ot-bad); --tone-edge: var(--ot-loss); }
.otr-blue, .otr-violet { --tone: var(--ot-text); --tone-edge: var(--ot-series-2); }
.otr-recap .otl-note { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: var(--ot-space-3) 0 0; }
.otr-share { display: flex; align-items: center; gap: var(--ot-space-3); margin-top: var(--ot-space-4); color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
