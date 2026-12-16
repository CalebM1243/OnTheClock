/** The keeper page's styles, over the waiver page's. */
export const KEEPERS_CSS = `
.otk-grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.otk-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otk-grid input, .otk-search input, .otk-list input { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otk-grid input:focus-visible, .otk-search input:focus-visible, .otk-list input:focus-visible, .otk-found button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otk-list { list-style: none; margin: 0 0 16px; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.otk-list li { display: grid; grid-template-columns: 1fr auto auto; gap: 8px 12px; align-items: end; padding: 10px 12px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; }
.otk-list label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #cfd6df; width: 110px; }
.otk-list input[aria-invalid="true"] { border-color: #ff8a7a; }
.otk-name { font-size: 16px; align-self: center; }
.otk-name small, .otk-found small, .otk-table small { color: #a7b1bf; font-size: 13px; }
@media (max-width: 640px) { .otk-list li { grid-template-columns: 1fr auto; } .otk-name { grid-column: 1 / -1; } }
.otk-search { display: flex; flex-direction: column; gap: 8px; }
.otk-search label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otk-found { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otk-found button { width: 100%; min-height: 44px; padding: 0 14px; text-align: left; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; cursor: pointer; }
.otk-found button:hover { border-color: #5c4512; }
.otk-verdict { font-size: 18px; margin: 16px 0 8px; }
.otk-keep { color: #7bd88f; }
.otk-caption { text-align: left; color: #a7b1bf; font-size: 13px; padding-bottom: 6px; }
.otk-table th[scope="row"] { font-weight: 600; }
.otk-table th.num, .otk-table td.num { text-align: right; }
@media (max-width: 640px) { .otk-table { font-size: 14px; } }
`;
