// A Vite plugin for the dashboard build: going from one page to the next fades instead of
// blinking (#1503). The rule has to be in each page's own HTML: a style sheet that arrives
// later is too late for the page being opened. Browsers that don't know it ignore it.
// A live or practice draft opts out again (src/site/NoFade.tsx, src/site/theme-init.js).

/** The old page's words leave in the first half and the new one's arrive in the second, so
 * two titles never lie over each other. The bar, menu and logo are named, so they stay put.
 * Only what is shown takes a name: a hidden menu takes none. The bar takes its name only
 * while a fade runs (`data-fading`, set by src/site/theme-init.js): a named element cannot
 * blur what lies behind it, and at rest the bar is glass. */
export const PAGE_FADE_CSS =
    "@media(prefers-reduced-motion:no-preference){" +
    "@view-transition{navigation:auto}" +
    "[data-fading] .ot-bar{view-transition-name:ot-bar}" +
    ".ot-sitenav{view-transition-name:ot-menu}" +
    ".ots-logoline{view-transition-name:ot-logo}" +
    "::view-transition-group(*){animation-duration:100ms;animation-timing-function:ease-out}" +
    "::view-transition-old(root){animation:50ms ease-out both ot-o}" +
    "::view-transition-new(root){animation:50ms ease-out 50ms both ot-n}" +
    "@keyframes ot-o{to{opacity:0}}" +
    "@keyframes ot-n{from{opacity:0}}" +
    "}";

export function pageFadePlugin() {
    return {
        name: "ontheclock-page-fade",
        transformIndexHtml: {
            order: "post",
            handler: (html) =>
                html.replace(
                    "</head>",
                    () => `<style data-page-fade>${PAGE_FADE_CSS}</style>\n</head>`,
                ),
        },
    };
}
