/** The box that finds a player by name (Search.tsx), wherever it stands. */
export const PLAYER_SEARCH_CSS = `
.otbp-search { display: grid; gap: var(--ot-space-1); }
:is(#app, .ots-frame) .otbp-search input { box-sizing: border-box; width: 100%; min-height: var(--ot-control); }
.otbp-found { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); }
:is(#app, .ots-frame) .otbp-found button { border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; box-shadow: none; color: var(--ot-text); font: inherit; cursor: pointer; display: flex; align-items: center; justify-content: flex-start; gap: var(--ot-space-2); width: 100%; min-height: var(--ot-control); text-align: left; }
.otbp-found button > span:not(.op-pic) { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
`;
