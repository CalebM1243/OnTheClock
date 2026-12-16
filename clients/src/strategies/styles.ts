/** The strategies page's own styles, on top of the stats page's (`stats/styles.ts`).
 * Verdict colours are checked against the card surface #171c23 (text contrast >= 4.5). */
export const STRATEGIES_CSS = `
.ots-frame { min-width: 0; }
.otg-card table { display: table; table-layout: fixed; }
.otg-card th, .otg-card td { white-space: normal; overflow-wrap: anywhere; }
.otg-nav { display: flex; gap: 16px; flex-wrap: wrap; }
.otg-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.otg-head h3 { margin: 0; }
.otg-rule { margin: 6px 0; color: #eef1f5; font-size: 15px; }
.otg-verdict { font-size: 13px; font-weight: 700; padding: 3px 10px; border-radius: 999px; border: 1px solid currentColor; white-space: nowrap; }
.otg-helps, .otg-leans-helps { color: #5fd08a; }
.otg-hurts, .otg-leans-hurts { color: #f08a8a; }
.otg-mixed, .otg-noise, .otg-too-small { color: #a7b1bf; }
.otg-evidence { margin: 4px 0 0; color: #7d8794; font-size: 13px; }
.otg-pending { color: #8ab8ff; }
.otg-caption { caption-side: top; text-align: left; color: #a7b1bf; font-size: 13px; padding-bottom: 4px; }
.otg-weeks { color: #7d8794; font-weight: 400; }
`;
