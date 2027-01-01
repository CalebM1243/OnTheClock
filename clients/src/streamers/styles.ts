import { CLUB_LOGO_CSS } from "../teams/logo.styles";
import { NARROW_CSS } from "../site/narrow.styles";

/** Defenses and kickers: one table, the club's column staying as the weeks scroll. */
export const STREAMERS_CSS = `${NARROW_CSS}
.ost-note, .ost-why { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ost-why { color: var(--ot-text); }
.ost-said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.ost-two { align-self: flex-start; max-width: 100%; white-space: normal; }
.ost-two[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
.ost-scroll { overflow-x: auto; max-width: 100%; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.ost-grid { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.ost-grid th, .ost-grid td { padding: var(--ot-space-2); border-bottom: 1px solid var(--ot-line); text-align: center; vertical-align: middle; }
.ost-grid thead th { white-space: nowrap; font-size: var(--ot-text-sm); }
.ost-grid thead button { min-height: 44px; min-width: 56px; border: 0; background: transparent; color: inherit; font: inherit; font-weight: 700; cursor: pointer; }
.ost-grid th[aria-sort] button { text-decoration: underline; text-underline-offset: 4px; }
.ost-grid tr > :first-child { position: sticky; left: 0; z-index: 1; min-width: 104px; max-width: 200px; text-align: left; background: var(--ot-surface); }
.ost-name, .ost-holder, .ost-points, .ost-vs { display: block; }
.ost-name { font-size: var(--ot-text-sm); font-weight: 600; }
.ost-who { display: flex; align-items: center; gap: 6px; min-width: 0; }
.ost-words { display: block; min-width: 0; max-width: 200px; }
.ost-grid .ont-logo { white-space: nowrap; width: 24px; height: 24px; }
.ost-grid .ont-logo img { width: 18px; height: 18px; }
.ost-holder { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; }
.ost-grid tr[data-holder="free"] .ost-holder, .ost-grid tr[data-holder="yours"] .ost-holder { color: var(--ot-text); font-weight: 700; }
.ost-points { font-size: var(--ot-text-md); font-weight: 700; }
.ost-vs { font-size: var(--ot-text-xs); white-space: nowrap; }
/* A small phone: all four weeks on screen, their headings on two lines. */
@media (max-width: 479px) {
  .ost-grid th, .ost-grid td { padding-inline: 2px; }
  .ost-grid thead th { white-space: normal; }
  .ost-grid thead button { min-width: 44px; padding: 0; }
  .ost-who { gap: 4px; }
  .ost-words { max-width: none; }
  .ost-grid tr > :first-child { min-width: 72px; max-width: 0; width: 38%; padding-left: var(--ot-space-1); }
  /* With large text the column keeps room for its own heading. */
  .ost-grid thead th:first-child { min-width: max(72px, 5em); }
}
@media (max-width: 359px) {
  .ost-grid tr > :first-child { width: 40%; }
  .ost-who { gap: 3px; }
  .ost-grid .ont-logo { width: 14px; height: 14px; }
  .ost-grid .ont-logo img { width: 12px; height: 12px; }
  .ost-grid .ont-logo-letters span { display: none; }
  .ost-name { font-size: var(--ot-text-xs); }
}
.ost-grid td[data-shade="1"] { background: color-mix(in srgb, var(--ot-accent-mark) 8%, transparent); }
.ost-grid td[data-shade="2"] { background: color-mix(in srgb, var(--ot-accent-mark) 16%, transparent); }
.ost-grid td[data-shade="3"] { background: color-mix(in srgb, var(--ot-accent-mark) 24%, transparent); }
.ost-grid td[data-shade="4"] { background: color-mix(in srgb, var(--ot-accent-mark) 32%, transparent); }
${CLUB_LOGO_CSS}`;
