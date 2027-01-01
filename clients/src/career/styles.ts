export const CAREER_CSS = `
.ocr-headline { font: 700 var(--ot-text-lg)/1.3 var(--ot-font-head); margin: 0; }
.ocr-numbers { display: grid; grid-template-columns: repeat(2, 1fr); gap: var(--ot-space-3); }
.ocr-numbers dt { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ocr-numbers dd { margin: 0; font: 700 var(--ot-text-xl)/1.2 var(--ot-font-head); }
@media (min-width: 900px) { .ocr-numbers { grid-template-columns: repeat(3, 1fr); } }
.ocr-card h2 { margin: 0 0 var(--ot-space-2); }
.ocr-card ul { list-style: none; margin: 0; padding: 0; }
.ocr-shelf { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ocr-shelf li { display: flex; flex-direction: column; padding: var(--ot-space-2) var(--ot-space-3);
  border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); overflow-wrap: anywhere; }
.ocr-seasons li { display: grid; grid-template-columns: auto 1fr; gap: var(--ot-space-1) var(--ot-space-3);
  padding: var(--ot-space-2) 0; }
.ocr-seasons li > span:last-child { grid-column: 2; }
.ocr-bar { height: 0.6rem; align-self: center; background: var(--ot-line); border-radius: var(--ot-radius-sm); }
.ocr-bar span { display: block; height: 100%; background: var(--ot-accent); border-radius: var(--ot-radius-sm); }
.ocr-taken li { display: flex; gap: var(--ot-space-3); align-items: center; padding: var(--ot-space-2) 0; }
.ocr-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.ocr-who small, .ocr-note { color: var(--ot-muted); }
.ocr-site { color: var(--ot-muted); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm);
  padding: 0 var(--ot-space-1); font-weight: 400; }
.ocr-leagues li { display: flex; flex-direction: column; padding: var(--ot-space-2) 0;
  border-top: 1px solid var(--ot-line); overflow-wrap: anywhere; }
`;
