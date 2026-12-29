/** The dynasty roster's page under More (DynastyRoster.tsx). */
export const WORTH_CSS = `
.otl-worth { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ots-frame .otl-worth h2, .ots-frame .otl-worth p { margin: 0; }
.otl-worth-sum { display: flex; gap: var(--ot-space-5); }
.otl-worth-sum .otl-fig { align-items: flex-start; }
.otl-worth-list { list-style: none; margin: 0; padding: 0; }
.otl-worth-list > li { break-inside: avoid; border-bottom: 1px solid var(--ot-line); }
.otl-worth-head { max-width: none; display: flex; gap: var(--ot-space-6); color: var(--ot-muted); }
.ots-frame .otl-worth .otl-worth-head { margin-bottom: calc(-1 * var(--ot-space-4)); }
.otl-worth-head > span { flex: 1; text-align: right; font-size: var(--ot-text-xs); }
.otl-worth-go { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
@media (max-width: 899px) { .otl-worth-list:not([data-all="true"]) > li:nth-child(n+6), .otl-worth-head > span + span { display: none; } }
@media (min-width: 900px) { .otl-worth-go > [data-few="true"] { display: none; } .otl-worth-list { columns: 2; column-gap: var(--ot-space-6); } }
`;
