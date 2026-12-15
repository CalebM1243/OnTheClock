/** The account page's own styles, over the dashboard's and the stats page's. */
export const ACCOUNT_CSS = `
#app { height: auto; display: block; }
.ots-frame { max-width: 720px; }
.ots-card h2 { margin: 0 0 10px; font-size: 19px; }
.ots-card p { color: #cfd6df; }
.ota-facts { display: grid; grid-template-columns: minmax(120px, 16em) minmax(0, 1fr); gap: 8px 16px; margin: 0 0 12px; }
/* A phone has no room for two columns: each value goes under its name. */
@media (max-width: 520px) { .ota-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; } .ota-facts dd + dt { margin-top: 10px; } }
.ota-facts dt { color: #a7b1bf; }
.ota-facts dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.ota-danger { border-color: #5a2c22; }
.ota-form { padding: 0; margin: 0; max-width: none; }
.ota-form .ota-delete { background: #ff8a5c; color: #1d0c05; }
.ota-form .ota-delete:disabled { background: #3a3f47; color: #cfd6df; cursor: not-allowed; }
.ots-meaning a { padding: 12px 0; }
.ota-links { display: flex; gap: 18px; flex-wrap: wrap; margin-top: 24px; }
.ota-links a { display: inline-flex; align-items: center; min-height: 44px; font-size: 14px; font-weight: 600; }
.ots-status button { height: 44px; padding: 0 16px; border-radius: 12px; border: 0; background: #ffb224; color: #1a1304; font: inherit; font-weight: 700; }
`;
