/** The extension page's own styles, over the shared site look and the stats page's. */
export const GETEXT_CSS = `
/* The frame is as wide as every other page's (#1308); reading text stays narrow. */
.ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; }
.ots-card p, .ote-steps { color: var(--ot-text-2); overflow-wrap: anywhere; }
.ote-steps { padding-left: 1.4em; }
.ote-steps li { margin-bottom: var(--ot-space-3); }
.ote-download { display: inline-flex; align-items: center; min-height: var(--ot-control); text-decoration: none; }
.ote-phone { border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3) var(--ot-space-4); margin-bottom: var(--ot-space-4); }
#ote-version { overflow-wrap: anywhere; }
`;
