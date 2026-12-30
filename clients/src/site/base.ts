/**
 * The shared look of every dashboard page (everything under /app/ except the draft
 * panel itself): the page frame and header, cards, buttons, form fields, tables, the
 * segmented control and the tab bar. Built only from the tokens in tokens.ts.
 *
 * Element rules are wrapped in `:where()` so they weigh nothing: a page's own rule
 * always wins over them without `!important`. Class names keep the `ots-` prefix the
 * pages already use for the frame, header and card.
 */
import { BRAND_CSS } from "./Brand";
import { PIECES_CSS } from "./pieces";
import { SIDEWAYS, SITE_NAV_CSS } from "../ui/SiteNav";
import { RESET_CSS, TOKENS_CSS, TYPE } from "./tokens";
import { WIDE_CSS } from "./wide";

/** The page's frame and header, also given to the plain-HTML pages (site/chrome-draw.tsx). */
export const FRAME_CSS = `
.ots-frame { width: 100%; min-width: 0; max-width: 1080px; margin: 0 auto; padding: max(var(--ot-space-5), env(safe-area-inset-top)) max(var(--ot-space-5), env(safe-area-inset-right)) max(var(--ot-space-8), env(safe-area-inset-bottom)) max(var(--ot-space-5), env(safe-area-inset-left)); box-sizing: border-box; display: flex; flex-direction: column; gap: var(--ot-space-4); }
.ots-blocked { margin: var(--ot-space-2) 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-header { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-4); flex-wrap: wrap; padding-bottom: var(--ot-space-3); margin-bottom: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); }
.ots-header .ots-logoline { margin: 0; display: flex; align-items: center; }
${BRAND_CSS}@media (max-width: 720px) {
  .ots-header .ots-logoline { flex: 1 1 0; min-width: 0; flex-wrap: wrap; row-gap: 0; }
  .ots-header { padding-bottom: var(--ot-space-2); min-height: 53px; box-sizing: border-box; }
}
/* A phone on its side: the page's head takes as little height as fingers allow. */
@media ${SIDEWAYS} {
  .ots-frame { gap: var(--ot-space-2); padding-top: env(safe-area-inset-top, 0px); }
  .ots-header { min-height: 48px; box-sizing: border-box; padding-bottom: 0; margin-bottom: 0; }
}
@media (max-width: 520px) {
  .ots-frame { padding: max(var(--ot-space-3), env(safe-area-inset-top)) max(var(--ot-space-3), env(safe-area-inset-right)) max(var(--ot-space-7), env(safe-area-inset-bottom)) max(var(--ot-space-3), env(safe-area-inset-left)); gap: var(--ot-space-3); }
}
/* A tap is answered by the thing touched, at once, and never by the browser's blue box: a
 * button shrinks; a link, a tab, a fold and a row that opens something are tinted, on top of
 * whatever color they have. (A player's row and the matchup card tint their whole width.) */
.ots-frame { -webkit-tap-highlight-color: transparent; }
.ots-frame :is(a, summary, button):not(.ot-btn, .ot-tap, .ot-cover, :disabled):active { background-image: linear-gradient(var(--tint), var(--tint)); --tint: color-mix(in srgb, var(--ot-text) 9%, transparent); }
`;

const SHELL = `
${RESET_CSS}
/* No lone last word. */
:where(.ots-card, .ots-page, .ots-title, .ots-empty, .ots-about, .ots-problem, .otl-calm) > p, .ots-meaning, .ots-footer, .otl-note, .otl-menu-text span { text-wrap: pretty; }
#app:has(> .ots-frame) { display: block; height: auto; }
${FRAME_CSS}.ots-pages { display: flex; flex-wrap: wrap; gap: 2px; margin: calc(-1 * var(--ot-space-1)) 0 0; }
.ots-pages a { display: inline-flex; align-items: center; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border-bottom: 2px solid transparent; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; white-space: nowrap; }
.ots-pages a:hover { color: var(--ot-text); }
.ots-pages a[aria-current="page"] { color: var(--ot-text); border-bottom-color: var(--ot-accent-mark); }
/* Windows contrast themes drop fills and colors: the current page keeps the only bar. */
@media (forced-colors: active) { .ots-pages a { border-bottom-color: Canvas; text-decoration: none; } .ots-pages a[aria-current="page"] { border-bottom: 4px solid Highlight; } }
.ots-backed { position: relative; }
.ots-back { position: absolute; top: -4px; left: -12px; margin: 0; }
.ots-back a { display: flex; align-items: center; justify-content: center; width: var(--ot-control); height: var(--ot-control); color: var(--ot-link); }
.ots-backed .ots-title h1 { padding-left: 28px; }
@media (max-width: 480px) { .ots-pages { gap: 0; } .ots-pages a { padding: 0 6px; font-size: var(--ot-text-sm); } .ots-pages:has(a:nth-child(6)) { justify-content: space-between; } .ots-pages:has(a:nth-child(6)) a { padding: 0 3px; } }
.ots-header > a { font-size: var(--ot-text-sm); display: inline-flex; align-items: center; min-height: var(--ot-control); }
.ots-page { display: flex; flex-direction: column; gap: var(--ot-space-4); }

/* The fill shows a card's edge. The clear border keeps its size and shows in Windows'
   contrast themes, where fills are dropped. A page never restyles this; it picks a
   variant below (tests/shared-pieces.test.ts). */
.ots-card { background: var(--ot-surface); border: 1px solid transparent; border-radius: var(--ot-radius-lg); padding: var(--ot-space-4); min-width: 0; box-sizing: border-box; }
.ots-card, .ots-league { box-shadow: var(--ot-card-shadow); }
.ots-card:is(.otl-leadcard, .otl-topcard, .otl-match) { box-shadow: var(--ot-lead-shadow); }
.ots-card.otl-leadcard { background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 55%); }
.ots-card.otl-topcard { background: linear-gradient(170deg, var(--ot-accent-bg), var(--ot-surface) 180px); }
/* A section that is not a card: no fill, no inset (the Board's tier lists). */
.ots-card[data-plain], .ots-card .ots-league { box-shadow: none; }
.ots-card[data-plain="true"] { background: transparent; border: 0; border-radius: 0; padding: var(--ot-space-2) 0 0; }
/* The one number-strip under a page's title: a line under it instead of a fill. */
.ots-card[data-plain="rule"] { background: transparent; border: 0; border-bottom: 1px solid var(--ot-line); border-radius: 0; padding: var(--ot-space-3) 0 var(--ot-space-4); }
/* A warning keeps its red edge: the line carries meaning. */
.ots-card[data-plain="rule"]:has(+ .ot-sitefoot) { border-bottom: 0; }
.ots-card[data-tone="danger"] { border: 2px solid var(--ot-bad); }
/* This week's and Lineup's matchup card on a phone: the first jobs must still fit the screen. */
@media (max-width: 520px) { .ots-card.otl-match { padding-top: var(--ot-space-2); padding-bottom: var(--ot-space-2); } }
@media (max-width: 520px) { .ots-card.otl-weekmain { padding-top: var(--ot-space-2); } }
@media (max-width: 379px) { .ots-card.otl-match { padding-top: var(--ot-space-1); padding-bottom: var(--ot-space-1); } }
.ots-card :where(h2) { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-lg); font-weight: 700; }
/* The headline font: the name, headings and the big numbers. Body text stays the device's
   own. Numbers keep equal widths. */
.ots-header h1, .ots-frame h2, .ots-frame .otl-mside-pts, .ots-frame .otl-now-num, .ots-frame .otl-odds-number, .ots-frame .ots-big, .ots-frame .ots-hl-value, .ots-frame .ots-headline, .ots-frame .otw-big, .ots-frame .otl-trade-delta { font-family: var(--ot-font-head); font-variant-numeric: tabular-nums; letter-spacing: 0; }
.ots-card :where(h3) { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); font-weight: 650; }
.ots-card :where(h4) { margin: var(--ot-space-4) 0 var(--ot-space-1); font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.ots-card :where(p) { margin: 0 0 var(--ot-space-3); }
.ots-card :where(p:last-child) { margin-bottom: 0; }
.ots-meaning { margin: 0 0 var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-base); max-width: 75ch; }
.ots-footer { color: var(--ot-faint); font-size: var(--ot-text-sm); margin-top: var(--ot-space-2); }
.ots-status { text-align: center; color: var(--ot-muted); padding: var(--ot-space-8) 0; display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-3); }

:where(.ots-frame) :where(details) { font-size: var(--ot-text-sm); }
/* What a fold says once open is a sentence to read: the body size. Its summary, and any line
   with a class of its own (a caption, a label), keep theirs. */
:where(.ots-frame) :where(details) > :where(p:not([class])) { font-size: var(--ot-text-base); }
:where(.ots-frame) :where(summary) { cursor: pointer; color: var(--ot-text-2); min-height: 32px; display: list-item; line-height: 32px; }
/* Only pages inside .ots-frame get this. The static Guide, Terms and Privacy pages, the extension
   options page and the draft overlay's news fold (.otc-news) keep their own marks on purpose. */
/* One mark for everything that opens: a chevron that turns when open. It is a ::before so it
   survives a page giving its own summary display:flex, which hides the browser's marker. */
.ots-frame summary { list-style: none; }
.ots-frame summary::-webkit-details-marker { display: none; }
.ots-frame summary::before { content: ""; display: inline-block; flex: none; box-sizing: border-box; width: 7px; height: 7px; margin: 0 10px 2px 3px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); transition: transform var(--ot-fast); }
.ots-frame details[open] > summary::before { transform: rotate(45deg); margin-bottom: 4px; }
:where(.ots-frame) :where(details) { margin: 0; }
/* A card that is itself a fold: closed, it is one tap row. */
@media (pointer: coarse) { :where(.ots-frame) :where(summary) { min-height: var(--ot-control); box-sizing: border-box; padding: 12px 0; line-height: 1.5; } }
.ots-frame details.ots-card { padding-top: 0; padding-bottom: 0; }
/* The one fold of explanations: a line above it, no fill of its own (never a card in a card). */
.ots-about { margin-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ots-frame .ots-about > summary { display: flex; align-items: center; min-height: var(--ot-control); padding: 0; line-height: 1.4; color: var(--ot-muted); }
.ots-frame .ots-about > summary + p:has(button) { margin-top: var(--ot-space-2); }
.ots-frame .ots-about p { margin: 0 0 var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-base); font-weight: 400; }
.ots-frame details.ots-card > summary { display: flex; gap: 0 var(--ot-space-1); align-items: center; min-height: 48px; padding: 0; line-height: 1.4; }
.ots-frame details.ots-card[open] { padding-bottom: var(--ot-space-4); }
/* A closed fold that ends a card: its tap row is mostly air, so it sits in the card's own padding. */
.ots-frame .ots-card > details:last-child:not([open]) { margin-bottom: calc(-1 * var(--ot-space-3)); }
:where(.ots-frame) :where(table) { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); }
:where(.ots-frame) :where(th, td) { text-align: left; padding: var(--ot-space-2) var(--ot-space-3) var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); vertical-align: top; }
:where(.ots-frame) :where(thead th, th[scope="col"]) { color: var(--ot-muted); font-weight: 600; font-size: var(--ot-text-xs); text-transform: uppercase; letter-spacing: .05em; vertical-align: bottom; }
:where(.ots-frame) :where(td.num, th.num) { text-align: right; }
`;

/** Buttons: `.ot-btn` is the plain one, `data-kind="primary"` the one amber action on a
 * screen, `data-kind="quiet"` a text-like button. Bare buttons in a card get the plain
 * look too, so a page that forgot a class still fits. */
const BUTTONS = `
:where(.ots-frame) :where(button) { font: inherit; color: inherit; cursor: pointer; }
:where(.ots-frame) :where(button:disabled) { cursor: not-allowed; }
.ot-btn, :where(.ots-card) :where(button:not([class])) { display: inline-flex; align-items: center; justify-content: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; white-space: nowrap; box-sizing: border-box; }
.ot-btn { box-shadow: var(--ot-btn-shadow); }
/* On a line of its own, with large text, it takes a second line instead of leaving the card. */
:is(.ots-card, .ots-league-fill, .otd-setup) > .ot-btn { white-space: normal; }
/* A chart keeps its size, so the words on it keep theirs. */
svg { --ot-text-xs: ${TYPE.xs}px; --ot-text-sm: ${TYPE.sm}px; }
a.ot-btn { text-decoration: none; }
.ot-btn:hover:not(:disabled), :where(.ots-card) :where(button:not([class]):hover:not(:disabled)) { border-color: var(--ot-muted); }
.ot-btn[data-wrap="true"] { white-space: normal; text-align: center; padding-top: var(--ot-space-1); padding-bottom: var(--ot-space-1); }
.ot-btn[data-kind="primary"] { background: var(--ot-accent); border-color: var(--ot-accent-edge); color: var(--ot-accent-ink); font-weight: 700; }
.ot-btn[data-kind="primary"]:hover:not(:disabled) { background: var(--ot-accent-hover); border-color: var(--ot-accent-hover); }
.ot-btn[data-kind="quiet"] { background: transparent; box-shadow: none; border-color: transparent; color: var(--ot-link); padding: 0 var(--ot-space-2); }
.ot-btn:disabled, .ots-frame .ot-btn[aria-disabled="true"] { background: var(--ot-raised); box-shadow: none; border-color: var(--ot-line); color: var(--ot-muted); }
`;

/** Form fields: a label above its input or select, all 44 px high. */
const FIELDS = `
:where(.ots-frame) :where(label) { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
:where(.ots-frame) :where(input:not([type="checkbox"], [type="radio"]), select, textarea) { box-sizing: border-box; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); font: inherit; font-size: var(--ot-text-base); min-width: 0; }
/* Safari on iPhone zooms the page in on a field whose text is under 16px, and stays there. */
/* Under 16 px an iPhone zooms the page in when a box is tapped. The id beats a page's own
   \`font: inherit\`; zooming stays on for people who need it (no maximum-scale). */
@media (pointer: coarse) { :is(#app, .ots-frame) :is(input:not([type="checkbox"], [type="radio"]), select, textarea) { font-size: max(16px, 1em); } }
:where(.ots-frame) :where(input, textarea)::placeholder { color: var(--ot-muted); opacity: 1; }
:where(.ots-frame) :where(input:hover, select:hover) { border-color: var(--ot-muted); }
:where(.ots-frame) :where(input[aria-invalid="true"]) { border-color: var(--ot-bad); }
/* Fields fit what goes in them. The id beats a page's own sizes and \`background:\` shorthand;
   borders stay at the low weight above, so hover and errors still show. */
:is(#app, .ots-frame) :is(input:not([type="checkbox"], [type="radio"], [type="range"], [type="file"]), select, textarea) { min-height: 48px; max-width: min(420px, 100%); border-radius: var(--ot-radius-md); background-color: var(--ot-inset); }
:is(#app, .ots-frame) :is(input[type="number"], input[inputmode="numeric"], input[inputmode="decimal"]) { max-width: 120px; }
:is(#app, .ots-frame) :is(select, input[type="search"]) { background-repeat: no-repeat; }
:is(#app, .ots-frame) select { appearance: none; padding-right: 36px; background-image: linear-gradient(45deg, transparent calc(50% - 1px), var(--ot-muted) 0 calc(50% + 1px), transparent 0), linear-gradient(-45deg, transparent calc(50% - 1px), var(--ot-muted) 0 calc(50% + 1px), transparent 0); background-size: 6px 6px; background-position: right 18px center, right 12px center; }
:is(#app, .ots-frame) input[type="search"] { padding-left: 36px; background-image: radial-gradient(circle, transparent 3.5px, var(--ot-muted) 4px 5.5px, transparent 6px), linear-gradient(45deg, transparent calc(50% - 1px), var(--ot-muted) 0 calc(50% + 1px), transparent 0); background-size: 12px 12px, 5px 5px; background-position: left 12px center, left 21px top calc(50% + 5px); }
@media (min-width: 481px) { :is(#app, .ots-frame) select { width: fit-content; min-width: 160px; } }
/* Contrast themes keep the system's own arrow, which they color. */
@media (forced-colors: active) { :is(#app, .ots-frame) select { appearance: auto; background-image: none; } }
`;

/** Two ways to switch views. `.ot-seg` is a segmented control for 2-4 short choices
 * (Sleeper / ESPN); `.ot-tabbar` is a row of tabs that scrolls sideways on a phone
 * instead of wrapping (the League page's sections). Both mark the chosen button with
 * `aria-pressed="true"` (or `aria-selected` on a real tab). */
const SWITCHES = `
.ot-seg, .otl-platforms { display: inline-flex; gap: var(--ot-space-1); padding: var(--ot-space-1); border-radius: var(--ot-radius-md); background: var(--ot-inset); border: 1px solid var(--ot-line); align-self: flex-start; max-width: 100%; box-sizing: border-box; flex-wrap: wrap; }
.ot-seg button, .otl-platforms button { min-height: 36px; min-width: 72px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-sm); border: 0; background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ot-seg button:hover:not([aria-pressed="true"]), .otl-platforms button:hover:not([aria-pressed="true"]) { color: var(--ot-text); background: var(--ot-raised); }
.ot-seg button[aria-pressed="true"], .otl-platforms button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
@media (pointer: coarse) { .ot-seg button, .otl-platforms button { min-height: 40px; } }
@media (max-width: 359px) { .ot-seg { display: flex; } .ot-seg button { flex: 1 1 auto; min-width: 0; padding: 0 var(--ot-space-2); white-space: normal; } }
/* In a Windows contrast theme the chosen one takes the system's highlight. */
@media (forced-colors: active) { .ot-seg button[aria-pressed="true"], .ot-seg button[aria-checked="true"], .ot-seg label:has(input:checked), .otl-platforms button[aria-pressed="true"], .ot-chips button[aria-pressed="true"], button.otb-chip[aria-pressed="true"] { background: Highlight !important; color: HighlightText !important; border-color: Highlight !important; forced-color-adjust: none; } }

.ot-tabbar { display: flex; gap: var(--ot-space-1); overflow-x: auto; scrollbar-width: none; border-bottom: 1px solid var(--ot-line); margin: 0; padding: 0; max-width: 100vw; box-sizing: border-box; }
.ot-tabbar::-webkit-scrollbar { display: none; }
.ot-tabbar button { flex: none; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border: 0; border-bottom: 2px solid transparent; position: relative; background: transparent; color: var(--ot-muted); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; white-space: nowrap; cursor: pointer; }
.ot-tabbar button:hover { color: var(--ot-text); }
.ot-tabbar button[aria-pressed="true"], .ot-tabbar button[aria-selected="true"] { color: var(--ot-text); }
/* The mark under the chosen tab is its own box, so TabBar can slide it. */
.ot-tabbar button[aria-pressed="true"]::after, .ot-tabbar button[aria-selected="true"]::after { content: ""; position: absolute; left: 0; right: 0; bottom: -2px; border-bottom: 2px solid var(--ot-accent-mark); transform-origin: left; }
.ot-tabbar button:focus-visible { outline-offset: -2px; }
/* The smallest phones, where the system font is wide, keep 8 px between tabs. */
@media (max-width: 340px) { .ot-tabbar { gap: var(--ot-space-2); } .ot-tabbar button { padding-left: var(--ot-space-2); padding-right: var(--ot-space-2); } }
@media (forced-colors: active) { .ot-tabbar button { border-bottom-color: Canvas; } .ot-tabbar button[aria-pressed="true"], .ot-tabbar button[aria-selected="true"], .ot-tabbar button[aria-pressed="true"]::after, .ot-tabbar button[aria-selected="true"]::after { border-bottom-color: Highlight; } }
`;

/** Small shared pieces: badges, positive/negative numbers, empty states. */
const BITS = `
.ot-badge { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: var(--ot-radius-pill); font-size: var(--ot-text-xs); font-weight: 650; background: var(--ot-raised); border: 1px solid var(--ot-line-strong); color: var(--ot-text-2); white-space: nowrap; }
.ot-badge[data-tone="accent"] { background: var(--ot-accent-bg); border-color: var(--ot-accent-line); color: var(--ot-accent-text); }
.ot-badge[data-tone="good"] { background: var(--ot-good-bg); border-color: var(--ot-good-line); color: var(--ot-good); }
.ot-badge[data-tone="bad"] { background: var(--ot-bad-bg); border-color: var(--ot-bad-line); color: var(--ot-bad); }
/* Filter chips: one of a few, chosen white like .ot-seg. Amber is for actions only. */
.ot-chips { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ot-chips button { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: var(--ot-control); min-width: 48px; padding: 0 14px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line-strong); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ot-chips button:hover { border-color: var(--ot-muted); }
.ot-chips button[aria-pressed="true"] { background: var(--ot-text); border-color: var(--ot-text); color: var(--ot-bg); }
/* Several may be on at once: a check says which, and a row of them stays quiet. */
.ot-chips[data-many] button { padding: 0 var(--ot-space-3); color: var(--ot-muted); }
.ot-chips[data-many] button[aria-pressed="true"] { background: var(--ot-inset); border-color: var(--ot-line-strong); color: var(--ot-text); }
.ot-chips[data-many] button[aria-pressed="true"]::before { content: ""; width: 9px; height: 5px; border: solid currentColor; border-width: 0 0 2px 2px; transform: translateY(-2px) rotate(-45deg); }
/* A player's position: the draft panel's tinted tag, on every page. */
.ot-pos { --pos: var(--ot-pos-def); display: inline-flex; align-items: center; justify-content: center; flex: none; min-width: 34px; height: 20px; padding: 0 4px; box-sizing: border-box; border-radius: var(--ot-radius-sm); font-size: var(--ot-text-xs); font-weight: 700; background: var(--ot-raised); background: color-mix(in srgb, var(--pos) var(--ot-pos-tint), var(--ot-pos-ground)); color: var(--pos); }
/* .ot-hue: only the position's color, as --pos, for a bar or a drawn cell. */
.ot-hue { --pos: var(--ot-line-strong); } .ot-hue[data-pos="DEF"] { --pos: var(--ot-pos-def); }
.ot-pos[data-pos="QB"], .ot-hue[data-pos="QB"] { --pos: var(--ot-pos-qb); } .ot-pos[data-pos="RB"], .ot-hue[data-pos="RB"] { --pos: var(--ot-pos-rb); } .ot-pos[data-pos="WR"], .ot-hue[data-pos="WR"] { --pos: var(--ot-pos-wr); } .ot-pos[data-pos="TE"], .ot-hue[data-pos="TE"] { --pos: var(--ot-pos-te); } .ot-pos[data-pos="K"], .ot-hue[data-pos="K"] { --pos: var(--ot-pos-k); }
.ots-frame .ot-up { color: var(--ot-good); }
.ots-frame .ot-down { color: var(--ot-bad); }
.ot-flat { color: var(--ot-muted); }
.ot-empty { padding: var(--ot-space-7) var(--ot-space-4); text-align: center; color: var(--ot-muted); border: 1px dashed var(--ot-line-strong); border-radius: var(--ot-radius-lg); }

`;

/** Small movements on what was touched or just arrived. Only opacity and transform move,
 * apart from the hover fill; the last rule turns all of it off. What changes in its place is
 * moved by ui/motion.ts. */
const MOTION = `
.ots-frame button, .ot-btn { transition: background-color var(--ot-fast), border-color var(--ot-fast), transform var(--ot-fast); }
.ots-frame button:not(.ot-cover, .ot-tap, .otl-job-go, :disabled):active, .ot-btn:not(:disabled):active { transform: scale(0.97); }
/* A button that covers its card (class "ot-cover"): its ::after is the card. It never takes a
 * transform, which would make it that cover's frame and shrink the cover out from under the
 * finger, so the tap would miss it; the card darkens instead. A card's own style may set the
 * cover's corners and its ring. */
.ot-cover::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); transition: background-color var(--ot-fast); }
.ots-frame .ot-cover:focus-visible { outline: none; }
.ot-cover:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ot-cover:not(:disabled):active::after { background: color-mix(in srgb, var(--ot-text) 9%, transparent); transition-duration: 0s; }
@media (hover: hover) {
  .ot-btn:not([data-kind]):hover:not(:disabled) { background: var(--ot-btn-hover); }
  :where(.ots-frame) :where(tbody tr:hover) { background: var(--ot-raised); }
}
@keyframes ot-in { from { opacity: 0; } }
/* A button whose answer takes a moment: a line runs along its foot, not before 300 ms. */
@keyframes ot-wait { from { transform: scaleX(0); } 60% { transform: none; opacity: .7; } to { opacity: 0; } }
button[data-busy="true"] { position: relative; overflow: hidden; }
button[data-busy="true"]::after { content: ""; position: absolute; inset: auto 0 0; height: 3px; background: currentColor; transform-origin: left; animation: ot-wait 1.2s 300ms ease-out infinite backwards; }
@keyframes ot-grow { from { transform: scaleX(0); } }
.ots-frame details[open] > :not(summary) { animation: ot-in var(--ot-slow) ease-out; }
/* A bar grows when it is first drawn; a redraw keeps the element, so it does not grow again. */
.ots-frame :is(.otl-chance > span, .otdy-bartrack i, .otdy-bar i, .osc-lp-bar i, .otb-bar i, .otb-fill) { transform-origin: left; animation: ot-grow var(--ot-slow) ease-out; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } ::backdrop { animation: none !important; } .ots-frame button:active, .ot-btn:active { transform: none !important; opacity: .8; } }
`;

/** The "Your league" bar the draft prep pages share (see LeagueBar.tsx). */
const LEAGUE_BAR = `
.ots-league { border: 1px solid transparent; border-radius: var(--ot-radius-lg); background: var(--ot-surface); padding: var(--ot-space-1) var(--ot-space-3); display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-league-line { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); }
.ots-league-line > div { flex: 1 1 calc(110 * var(--ot-u)); min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-3); position: relative; }
.ots-league-line strong { max-width: 100%; font-size: var(--ot-text-base); line-height: 1.35; font-weight: 700; color: var(--ot-text); overflow-wrap: anywhere; }
.ots-league-set { min-width: 0; font-size: var(--ot-text-sm); line-height: 1.35; color: var(--ot-text-2); overflow-wrap: anywhere; }
.ots-league-short { display: none; }
.ots-leaguechip.ots-league { border: 0; background: none; box-shadow: none; padding: 0; }
.ots-league-line .ots-chip { display: inline-flex; flex-wrap: wrap; align-items: center; column-gap: var(--ot-space-2); flex: 0 1 auto; min-width: 0; max-width: 100%; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); background: var(--ot-surface); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.ots-chip strong { min-width: 0; font-size: var(--ot-text-base); }
.ots-chip .ots-league-set { flex: 0 1 auto; }
.ots-chip svg { flex: none; }
.ots-league-line button { flex: none; }
.ots-todo { min-height: var(--ot-control); padding: 0; border: 0; background: none; color: var(--ot-text); font: 600 var(--ot-text-sm)/1 var(--ot-font); cursor: pointer; }
.ots-todo span { display: inline-flex; align-items: center; gap: 7px; height: 28px; padding: 0 10px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); white-space: nowrap; }
.ots-todo[data-left="true"] span::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--ot-accent-mark); }
.ots-todo:hover span, .ots-todo[aria-expanded="true"] span { background: var(--ot-line); }
@media (forced-colors: active) { .ots-todo span { border: 1px solid; } .ots-todo[data-left="true"] span::before { forced-color-adjust: none; background: CanvasText; } }
@media (max-width: 520px) { .ots-league { padding: 6px var(--ot-space-1) 6px var(--ot-space-3); } .ots-league-line { gap: 2px; } .ots-league-line > div { flex-direction: column; flex-wrap: nowrap; align-items: stretch; } .ots-league-line .ot-btn { padding: 0 10px; border-color: transparent; background: none; box-shadow: none; color: var(--ot-link); } .ots-league-set[data-short="true"] { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; } .ots-league-short { display: block; } .ots-league > :not(.ots-league-line) { margin-right: var(--ot-space-2); } .ots-league-fill:last-child { margin-bottom: var(--ot-space-1); } .ots-card .ots-league { padding-left: 0; padding-right: 0; border: 0; background: none; } .ots-card .ots-league > :not(.ots-league-line) { margin-right: 0; } }
.ots-league-form label[data-check="true"] select { border-color: var(--ot-accent-mark); }
.ots-league-form label[data-check="true"]::after { content: "Check this"; font-size: var(--ot-text-xs); color: var(--ot-accent-text); }
.ots-league-note { margin: 0; font-size: var(--ot-text-base); color: var(--ot-muted); }
.ots-drafts-only { margin: 0 var(--ot-space-3); font-size: var(--ot-text-base); color: var(--ot-muted); }
.ots-drafts-only strong { color: var(--ot-text); }
/* A link offered where its question comes up (#2535): text, with a finger's room. */
.ots-asked { display: inline-block; padding: 5px 0; margin: -5px 0; }
@media (pointer: coarse) { .ots-asked { padding: 13px 0; margin: -8px 0; } }
.ots-drafts-only a { display: inline-block; padding: 5px 0; margin: -5px 0; color: var(--ot-link); text-decoration: underline; }
@media (pointer: coarse) { .ots-drafts-only a { padding: 13px 0; margin: -8px 0; } }
/* On a phone the links stay in one line of their own. */
@media (max-width: 520px) { .ots-drafts-only strong { display: block; } .ots-drafts-only a { margin: -14px -2px; padding: 14px 2px; } }
@media (max-width: 520px) { .ots-card .ots-drafts-only { margin-left: 0; margin-right: 0; } }
@media print { .ots-drafts-only { display: none; } }
.ots-league-form { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: var(--ot-space-3); padding-bottom: var(--ot-space-2); }
.ots-league-form label { display: flex; flex-direction: column; gap: 4px; min-width: 0; font-weight: 600; }
:is(#app, .ots-frame) .ots-league-form select { width: 100%; min-width: 0; }
.ots-league-fill { display: flex; flex-direction: column; gap: var(--ot-space-2); border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-3); }
.ots-league-fill form { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: var(--ot-space-2); align-items: end; }
.ots-league-fill label { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.ots-league-fill > .ot-btn { align-self: flex-start; max-width: 100%; }
.ots-league-espn { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ots-ready { border-top: 1px solid var(--ot-line); padding: var(--ot-space-3) 0 var(--ot-space-1); font-size: var(--ot-text-base); }
.ots-ready p { margin: 0 0 var(--ot-space-2); }
.ots-ready-date strong { margin-right: 6px; } .ots-ready-date span { color: var(--ot-text-2); }
.ots-ready-fix { min-height: 24px; padding: 0 4px; margin: 0 -4px; border: 0; background: none; color: var(--ot-link); font: inherit; font-weight: 600; text-decoration: underline; cursor: pointer; }
.ots-ready-text a, .ots-ready-fix { display: inline-block; padding-top: 4px; padding-bottom: 4px; margin-top: -4px; margin-bottom: -4px; min-height: 24px; box-sizing: border-box; }
@media (pointer: coarse) { .ots-ready-text a, .ots-ready-fix { min-height: 44px; min-width: 44px; padding-top: 12px; padding-bottom: 12px; margin-top: -12px; margin-bottom: -12px; } .ots-ready li + li { margin-top: var(--ot-space-3); } }
.ots-ready-remind label { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; font-weight: 700; }
.ots-ready-remind input { width: 22px; height: 22px; flex: none; accent-color: var(--ot-accent-mark); }
.ots-ready-remind input[aria-disabled="true"] { opacity: 0.6; }
.ots-ready .ots-ready-remind .ots-ready-hint { margin-top: calc(-1 * var(--ot-space-2)); padding-left: calc(22px + var(--ot-space-3)); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ots-ready ul { list-style: none; margin: 0 0 var(--ot-space-2); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-ready li { display: flex; gap: var(--ot-space-2); font-size: var(--ot-text-base); }
.ots-ready-mark { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 1.5em; color: var(--ot-muted); }
.ots-ready-done .ots-ready-mark { color: var(--ot-good); }
.ots-ready-warn .ots-ready-mark { color: var(--ot-warn); }
.ots-ready-text { min-width: 0; overflow-wrap: anywhere; }
.ots-ready-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
`;

/** The tokens and the shared look, for the top of every dashboard page's styles. */
export const SITE_CSS =
  TOKENS_CSS +
  SHELL +
  BUTTONS +
  FIELDS +
  SWITCHES +
  BITS +
  LEAGUE_BAR +
  PIECES_CSS +
  SITE_NAV_CSS +
  WIDE_CSS +
  MOTION;
