/** The extension page's own styles, over the shared site look and the stats page's. */
export const GETEXT_CSS = `
.ots-frame { max-width: 760px; }
.ots-card p, .ote-steps { color: var(--ot-text-2); }
.ote-steps { padding-left: 1.4em; }
.ote-steps li { margin-bottom: var(--ot-space-3); }
.ote-download { display: inline-flex; align-items: center; min-height: var(--ot-control); text-decoration: none; }
.ote-phone { border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3) var(--ot-space-4); margin-bottom: var(--ot-space-4); }
#ote-version { overflow-wrap: anywhere; }
.ote-check summary { cursor: pointer; min-height: var(--ot-control); display: flex; align-items: center; }
.ote-check p { overflow-wrap: anywhere; }
`;
