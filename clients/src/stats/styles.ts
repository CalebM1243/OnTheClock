/** The stats page's styles: the dashboard's dark surface and amber accent. The setup
 * form reuses the dashboard's (`.otd-setup`, from dashboard/styles.ts). */
export const STATS_CSS = `
html, body { margin: 0; min-height: 100%; background: #0f1318; color: #eef1f5; font: 16px/1.5 Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
a { color: #8ab8ff; }
.ots-frame { max-width: 1080px; margin: 0 auto; padding: 20px 18px 48px; box-sizing: border-box; }
.ots-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 4px 16px; flex-wrap: wrap; margin-bottom: 18px; padding-top: 6px; border-bottom: 1px solid #232b36; }
.ots-header h1 { margin: 0; padding-bottom: 10px; font-size: 18px; letter-spacing: -0.01em; display: flex; align-items: center; gap: 10px; }
.ots-header h1 svg { color: #ffb224; }
.ots-header h1 span { color: #8a95a5; font-weight: 500; padding-left: 12px; border-left: 1px solid #3a4452; font-size: 15px; }
.ots-header a { font-size: 14px; display: inline-flex; align-items: center; min-height: 44px; }
.ots-page { display: flex; flex-direction: column; gap: 18px; }
.ots-hero { padding: 26px 24px; border-radius: 18px; background: linear-gradient(135deg, #1d1a12 0%, #171c23 60%); border: 1px solid #3a3020; }
.ots-kicker { margin: 0; color: #ffb224; font-weight: 600; font-size: 14px; letter-spacing: .02em; text-transform: uppercase; }
.ots-hero h2 { margin: 6px 0 4px; font-size: 26px; font-weight: 600; }
.ots-big { font-size: 64px; font-weight: 800; color: #ffb224; line-height: 1; font-variant-numeric: tabular-nums; margin-right: 6px; }
.ots-sub { margin: 0 0 18px; color: #a7b1bf; }
.ots-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.ots-tile { background: #171c23; border: 1px solid #2a323d; border-radius: 12px; padding: 12px 14px; display: flex; flex-direction: column; gap: 2px; }
.ots-tile strong { font-size: 24px; font-variant-numeric: tabular-nums; }
.ots-tile span { color: #a7b1bf; font-size: 14px; }
.ots-card { background: #171c23; border: 1px solid #2a323d; border-radius: 16px; padding: 18px 20px; min-width: 0; }
.ots-card h3 { margin: 0 0 6px; font-size: 18px; }
.ots-card h4 { margin: 14px 0 0; font-size: 14px; font-weight: 600; color: #cfd6df; }
.ots-meaning { margin: 0 0 10px; color: #a7b1bf; font-size: 14px; }
.ots-sized { width: 100%; min-width: 0; }
.ots-chart { display: block; max-width: 100%; height: auto; margin: 6px 0; font-family: inherit; }
.ots-mark:hover circle, .ots-mark:hover rect[fill]:not([fill="transparent"]) { filter: brightness(1.2); }
.ots-legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; color: #cfd6df; margin: 4px 0; }
.ots-legend span { display: inline-flex; align-items: center; gap: 6px; }
.ots-legend i { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.ots-notes { margin: 10px 0; padding-left: 18px; color: #a7b1bf; font-size: 14px; }
.ots-notes li { margin: 3px 0; }
details { margin: 8px 0; font-size: 14px; }
summary { cursor: pointer; color: #cfd6df; padding: 2px 0; }
table { border-collapse: collapse; width: 100%; margin-top: 8px; font-variant-numeric: tabular-nums; display: block; overflow-x: auto; }
th, td { text-align: left; padding: 6px 10px 6px 0; border-bottom: 1px solid #2a323d; white-space: nowrap; }
th { color: #a7b1bf; font-weight: 600; }
.ots-source { display: inline-block; padding: 3px 0; margin-top: 6px; font-size: 13px; overflow-wrap: anywhere; }
@media (pointer: coarse) { summary { padding: 12px 0; } .ots-source { padding: 12px 0; } }
.ots-two { display: grid; grid-template-columns: 1fr; gap: 18px; }
@media (min-width: 900px) { .ots-two { grid-template-columns: 1fr 1fr; } }
.ots-highlights { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 18px; }
.ots-hl-value { display: block; font-size: 36px; font-weight: 800; color: #ffb224; font-variant-numeric: tabular-nums; margin-bottom: 4px; }
.ots-footer { color: #7d8794; font-size: 13px; margin-top: 6px; }
.ots-status { text-align: center; color: #a7b1bf; padding: 48px 0; display: flex; flex-direction: column; align-items: center; gap: 12px; }
.ots-status button { height: 44px; padding: 0 18px; border-radius: 12px; border: 0; background: #ffb224; color: #1a1304; font: inherit; font-weight: 700; cursor: pointer; }
a:focus-visible, summary:focus-visible, .ots-status button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
@media (max-width: 520px) { .ots-big { font-size: 48px; } .ots-hero { padding: 20px 16px; } .ots-card { padding: 14px; } }
`;
