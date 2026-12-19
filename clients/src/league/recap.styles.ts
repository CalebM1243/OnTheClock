/** The Season recap tab's own styles (after the league page's shared ones). */
export const RECAP_CSS = `
.otr-recap h2 { font-size: 11px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; color: #ffb224; margin: 0 0 18px; }
.otr-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: 22px 28px; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); }
.otr-award { display: flex; flex-direction: column; gap: 4px; padding: 4px 0 4px 14px; border-left: 3px solid var(--tone); }
.otr-title { color: #a7b1bf; font-size: 11px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.otr-winner { font-size: 20px; line-height: 1.2; letter-spacing: -0.01em; color: #fff; }
.otr-stat { font-size: 16px; font-weight: 700; color: var(--tone); font-variant-numeric: tabular-nums; }
.otr-detail { color: #cfd6df; font-size: 14px; }
.otr-gold { --tone: #ffb224; --tone-bg: #3a2a08; --tone-line: #6b4d10; }
.otr-red { --tone: #ff7a6b; --tone-bg: #3a1411; --tone-line: #6b2a24; }
.otr-green { --tone: #5fdc8f; --tone-bg: #0f3320; --tone-line: #1f6b40; }
.otr-blue { --tone: #7ab8ff; --tone-bg: #0f2540; --tone-line: #24497a; }
.otr-violet { --tone: #c49bff; --tone-bg: #2a1745; --tone-line: #523384; }
.otr-recap .otl-note { color: #a7b1bf; font-size: 13px; margin: 12px 0 0; }
.otr-share { display: flex; align-items: center; gap: 12px; margin-top: 14px; color: #a7b1bf; font-size: 14px; }
`;
