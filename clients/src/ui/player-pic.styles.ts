/** The player picture and cell (ui/PlayerPic.tsx), over the shared tokens. */
export const PLAYER_PIC_CSS = `
.op-pic { --logo-plate: #f8f1e6; --d: 40px; position: relative; flex: none; display: inline-block; width: var(--d); height: var(--d); vertical-align: middle; }
.op-s { --d: 28px; } .op-l { --d: 64px; }
.op-disc { display: flex; align-items: center; justify-content: center; width: 100%; height: 100%; border-radius: 50%; overflow: hidden; background: var(--team); color: var(--team-ink); box-shadow: inset 0 0 0 1px rgb(0 0 0 / .18); }
.op-disc-letters { background: var(--ot-raised, var(--team)); color: var(--ot-text-2, var(--team-ink)); box-shadow: inset 0 0 0 1px var(--ot-line, rgb(0 0 0 / .18)); }
.op-disc-logo { background: var(--logo-plate); box-shadow: inset 0 0 0 1px var(--ot-line-strong, var(--line)); }
.op-pic img { display: block; margin: 0; border: 0; max-width: none; background: none; }
.op-head { width: 100%; height: 100%; object-fit: cover; transform: scale(1.3); transform-origin: 50% 4%; }
.op-big-logo { width: 74%; height: 74%; object-fit: contain; }
.op-letters::after { content: attr(data-letters); }
.op-letters { font-size: calc(var(--d) * .36); font-weight: 750; letter-spacing: .01em; line-height: 1; }
.op-logo { position: absolute; right: -5px; bottom: -3px; width: calc(var(--d) * .36 + 5px); height: calc(var(--d) * .36 + 5px); border-radius: 50%; display: flex; align-items: center; justify-content: center; background: var(--logo-plate); box-shadow: 0 0 0 1px var(--ot-line-strong, var(--line)); }
.op-logo-img { width: 82%; height: 82%; object-fit: contain; }
/* The plate under a logo is cream in both looks, so a white or pale one needs an edge. */
.op-pic .op-logo-img, .op-pic .op-big-logo { filter: drop-shadow(0 0 1px rgb(42 25 17 / .65)); }
.op-lead { display: inline-block; margin-right: 10px; vertical-align: middle; line-height: 0; }
.op-cell { display: inline-flex; align-items: center; gap: 12px; min-width: 0; max-width: 100%; text-align: left; }
.op-words { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.op-name { font-weight: 650; color: var(--ot-text, var(--text)); overflow-wrap: anywhere; line-height: 1.25; }
.op-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 7px; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 500; line-height: 1.3; }
.op-pos { font-weight: 750; font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.op-pos[data-pos="QB"] { color: var(--ot-pos-qb); } .op-pos[data-pos="RB"] { color: var(--ot-pos-rb); } .op-pos[data-pos="WR"] { color: var(--ot-pos-wr); }
.op-pos[data-pos="TE"] { color: var(--ot-pos-te); } .op-pos[data-pos="K"] { color: var(--ot-pos-k); } .op-pos[data-pos="DEF"] { color: var(--ot-pos-def); }
.op-name-line { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 6px; min-width: 0; }
.op-turn { flex-basis: 100%; }
.op-injury { flex: none; padding: 1px 6px; border-radius: 6px; background: linear-gradient(var(--ot-bad-bg, var(--bad-bg)) 0 0) var(--ot-surface, var(--bg)); color: var(--ot-bad, var(--bad)); font-size: var(--ot-text-xs); font-weight: 600; line-height: 1.4; white-space: nowrap; }
.op-injury[data-quiet="true"] { background: var(--ot-raised, var(--chip)); color: var(--ot-text-2, var(--muted)); }
@media (forced-colors: active) { .op-disc, .op-logo { border: 1px solid CanvasText; } }
@media print { .op-pic { display: none; } }
`;
