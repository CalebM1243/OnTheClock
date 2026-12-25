/** The Managers page's own styles (after the league page's shared ones). */
export const PROFILES_CSS = `
.otl-badge { padding: 2px var(--ot-space-2); border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 650; white-space: nowrap; }
.otl-standouts .otl-team-sub { line-height: 1.6; }
.otl-mgr thead button { display: inline-flex; align-items: center; gap: 2px; min-height: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; letter-spacing: inherit; text-transform: inherit; text-align: inherit; white-space: normal; cursor: pointer; }
.otl-mgr th:not(:first-child) button { flex-direction: row-reverse; }
.otl-mgr .otl-sort { display: inline-flex; flex: none; visibility: hidden; transform: rotate(90deg); }
.otl-mgr .otl-sort[data-on] { visibility: visible; color: var(--ot-text); }
.otl-mgr .otl-sort[data-on="up"] { transform: rotate(-90deg); }
.otl-mgr th[aria-sort] { color: var(--ot-text); }
.otl-mgr td.num { font-weight: 650; white-space: nowrap; }
.otl-mgr .otl-meter { width: 64px; margin-left: auto; }
@media (max-width: 339px) { .otl-mgr .otl-meter { width: 48px; } }
.otl-mgr-net { display: inline-block; min-width: 5.5em; text-align: right; font-size: var(--ot-text-xs); font-weight: 500; color: var(--ot-text-2); }
.otl-mgr-net[data-tone="up"] { color: var(--ot-good); }
.otl-mgr-net[data-tone="down"] { color: var(--ot-bad); }
.ots-frame .otl-mgr .otl-mgr-regret { text-align: right; color: var(--ot-text-2); }
.otl-mgr-more { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; margin: -7px -4px -7px -6px; padding: 0; border: 0; background: none; color: var(--ot-muted); cursor: pointer; }
.otl-mgr-more > * { transform: rotate(90deg); }
.otl-mgr-more[aria-expanded="true"] > * { transform: rotate(-90deg); }
.otl-mgr-fold dl { display: grid; gap: var(--ot-space-2); margin: 0; }
.otl-mgr-fold dl > div { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
.otl-mgr-fold dt { color: var(--ot-muted); }
.otl-mgr-fold dd { margin: 0; text-align: right; font-weight: 600; overflow-wrap: anywhere; }
.otl-mgr-fold .otl-mgr-net { min-width: 0; margin-left: var(--ot-space-2); }
@media (max-width: 699px) {
  .otl-mgr [data-folded] { display: none; }
  .otl-mgr tr[data-open] > td { border-bottom: 0; }
}
@media (min-width: 700px) {
  .otl-mgr [data-phone] { display: none; }
  .otl-mgr .otl-meter { width: 96px; }
}
`;
