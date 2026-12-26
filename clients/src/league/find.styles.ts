/** Styles of the Waivers tab's "Look up a player" card (FindPlayer.tsx). The field is at least
 * 16 px so an iPhone doesn't zoom in on it. */
export const FIND_CSS = `
/* One column: a card with a form otherwise puts its heading beside it on a wide screen, and
 * a column as wide as the field wants to be runs off a narrow one. */
.ots-frame .otl-find { grid-template-columns: minmax(0, 1fr); }
.otl-find-form { display: flex; gap: var(--ot-space-2); }
.otl-find-form input { flex: 1 1 0; min-width: 0; box-sizing: border-box; height: 44px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: transparent; color: var(--ot-text); font: inherit; font-size: max(16px, 1em); }
.ots-frame .otl-find-form .ot-btn { flex: none; min-height: 44px; }
.otl-find-said p, .otl-find-wait { margin: var(--ot-space-3) 0 0; }
.otl-find-wait { color: var(--ot-muted); }
.otl-find .otl-rows { margin-top: var(--ot-space-2); }
.otl-find-state { display: block; color: var(--ot-text); font-weight: 600; }
.otl-find-sr { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
`;
