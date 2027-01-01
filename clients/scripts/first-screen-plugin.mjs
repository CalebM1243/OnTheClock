// A Vite plugin for the dashboard build: draws each page's header, title and grey shapes
// (src/site/first-screen.tsx) into its HTML, inside the boot placeholder, with only the
// style rules they use. On a slow phone the page is then there with the first answer from
// the server instead of after all of its code, and its links work at once. The app replaces
// it when it starts, exactly as it replaced the words "Opening Handcuff…", which now wait
// four seconds under the shapes.
import { resolve } from "node:path";

import { render } from "preact-render-to-string";
import { runnerImport } from "vite";

const SOURCE = resolve(import.meta.dirname, "../src/site/first-screen.tsx");
const HOLDER = '<otc-boot class="otc-boot" data-boot>';

/** The top-level rules of a style sheet: `{ head, body }`, with the comments left out. */
export function rules(css) {
    const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const found = [];
    let depth = 0;
    let start = 0;
    let open = 0;
    for (let i = 0; i < text.length; i += 1) {
        if (text[i] === "{") {
            if (depth === 0) open = i;
            depth += 1;
        } else if (text[i] === "}") {
            depth -= 1;
            if (depth === 0) {
                found.push({
                    head: text.slice(start, open).trim(),
                    body: text.slice(open + 1, i).trim(),
                });
                start = i + 1;
            }
        }
    }
    return found;
}

/** Splits a selector list at its commas, but not inside `:is(...)` or `[...]`. */
function parts(selector) {
    const out = [];
    let depth = 0;
    let from = 0;
    for (let i = 0; i < selector.length; i += 1) {
        const c = selector[i];
        if (c === "(" || c === "[") depth += 1;
        else if (c === ")" || c === "]") depth -= 1;
        else if (c === "," && depth === 0) {
            out.push(selector.slice(from, i));
            from = i + 1;
        }
    }
    return [...out, selector.slice(from)].map((part) => part.trim());
}

/** Whether every attribute a selector names is in the page. What stands on the page's root is
 * set by its first script (theme-init.js), so it counts as there. */
function hasAttributes(selector, html) {
    const below = selector.replace(/(?:^|\s)(?::root|html)\S*/g, " ");
    return [...below.matchAll(/\[([\w-]+)(?:="?([^"\]]*)"?)?\]/g)].every(([, name, value]) =>
        html.includes(value === undefined ? ` ${name}` : ` ${name}="${value}"`),
    );
}

/** Whether a selector could match something in the page: every class it needs is there, and
 * every attribute when the page's `html` is given. A list inside `:is()`, `:where()` or
 * `:has()` needs one of its choices; `:not()` needs nothing. */
export function couldMatch(selector, classes, tags, html = null) {
    const plain = selector.replace(/:not\((?:[^()]|\([^()]*\))*\)/g, "");
    const lists = [];
    const bare = plain.replace(/:(?:is|where|has)\(((?:[^()]|\([^()]*\))*)\)/g, (_all, list) => {
        lists.push(list);
        return " ";
    });
    if (!lists.every((list) => parts(list).some((part) => couldMatch(part, classes, tags, html))))
        return false;
    if (html !== null && !hasAttributes(bare, html)) return false;
    // There is no box to type in yet, and the buttons do nothing (the one for light and dark
    // isn't shown).
    if (/:placeholder-shown|::-webkit|(?:button|toggle)\S*:(?:hover|active|focus)/.test(plain))
        return false;
    if (html !== null && plain.includes(":disabled") && !html.includes(" disabled")) return false;
    const words = bare.replace(/\[[^\]]*\]/g, " ");
    const needs = [...words.matchAll(/\.([\w-]+)/g)].map((m) => m[1]);
    const named = [...words.matchAll(/(?:^|[\s>+~])([a-z][a-z0-9]*)/g)].map((m) => m[1]);
    return needs.every((name) => classes.has(name)) && named.every((tag) => tags.has(tag));
}

/** A `:not()`, left as it is, or the list of a `:where()`, which loses the choices that are not
 * in the page. An `:is()` keeps all of them: they decide how strong the rule is. */
const NOT_OR_WHERE = /:not\((?:[^()]|\([^()]*\))*\)|:where\(((?:[^()]|\([^()]*\))*)\)/g;

/** The rules of `css` that could apply to `html`, and the animations those rules name. */
export function usedCss(css, html) {
    const classes = new Set();
    for (const [, names] of html.matchAll(/\sclass="([^"]*)"/g))
        for (const name of names.split(/\s+/)) classes.add(name);
    const tags = new Set(["html", "body", "main"]);
    for (const [, tag] of html.matchAll(/<([a-z][a-z0-9]*)/g)) tags.add(tag);
    const keep = (list) =>
        list
            .map(({ head, body }) => {
                if (/^@(media|supports)/.test(head)) {
                    // Printing, contrast themes and a mouse can wait for the page's own styles.
                    if (/print|forced-colors|hover/.test(head)) return "";
                    const inner = keep(rules(body));
                    return inner === "" ? "" : `${head}{${inner}}`;
                }
                if (head.startsWith("@keyframes")) return `${head}{${body}}`;
                if (head.startsWith("@")) return "";
                const alive = parts(head).filter((part) => couldMatch(part, classes, tags, html));
                const short = alive.map((part) =>
                    part.replace(NOT_OR_WHERE, (all, list) =>
                        list === undefined
                            ? all
                            : `:where(${parts(list).filter((one) => couldMatch(one, classes, tags, html))})`,
                    ),
                );
                return short.length === 0 ? "" : `${short.join(",")}{${body}}`;
            })
            .join("");
    const kept = keep(rules(css));
    return kept
        .replace(/@keyframes ([\w-]+)\{(?:[^{}]|\{[^{}]*\})*\}/g, (all, name) =>
            new RegExp(`(?<!@keyframes )(?<![\\w-])${name}(?![\\w-])`).test(kept) ? all : "",
        )
        .replace(/\s+/g, " ")
        .replace(/\s*([{};,])\s*/g, "$1")
        .replace(/([\w-]): /g, "$1:");
}

/** Drops the named variables nothing in `css` reads (the tokens are many, the shapes few). */
export function withoutUnusedVars(css) {
    let now = css;
    for (;;) {
        const read = new Set([...now.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1]));
        const next = now.replace(/(--[\w-]+):[^;{}]*(;|(?=\}))/g, (all, name) =>
            read.has(name) ? all : "",
        );
        if (next === now) return now;
        now = next;
    }
}

/** The logo's two halves on a light page, as in ui/styles.ts: that sheet isn't here yet. */
const LIGHT_MARK = "{--ot-mark-starter:#d98a00;--ot-mark-backup:#2a1911}";

/** The League page's title: the one of the open tab, else a shape (site/first-screen.tsx). */
const TABS = ["week", "lineup", "waivers", "trade", "more", "leagues"];
/** The tabs of a league whose season is over, beside its first one (league/after-tabs.ts). */
const AFTER = ["recap", "standings", "league-history", "trade"];
export const TITLE_CSS =
    ".otc-first-league .otl-bar-line{min-height:59px}.otc-first-league .ots-skel-bar{width:46%;margin:4px 0}" +
    // On a phone the league's name stands in the header, so there is no second line here.
    "@media(max-width:720px){.otc-first-league .otl-bar-line{min-height:35px}.otc-first-league .otl-bar-text>.ots-skel-bar:last-child{display:none}}" +
    ".otc-first-league .otc-first-other{height:35px;width:38%;margin:0}.otc-first-title{display:none}" +
    TABS.map((id) => `:root[data-tab=${id}] .otc-first-title[data-for=${id}]`).join() +
    "{display:block}" +
    `:root:is(${TABS.map((id) => `[data-tab=${id}]`).join()}) .otc-first-other{display:none}` +
    // A league last seen with its season over: its own tabs, and the first one's other name.
    ":root[data-row] :is(.otl-tabs [data-in],.otc-first-title[data-for=week]),:root:not([data-row]) .otl-tabs [data-after]," +
    AFTER.map((id) => `:root:not([data-row~=${id}]) .otl-tabs [data-after=${id}]`).join() +
    "{display:none}:root[data-row][data-tab=week] .otc-first-title[data-for=over]{display:block}" +
    // Someone in several leagues: the line back to them, or, on their own page, only its title.
    ":root:not([data-several]) .otc-first-all,:root[data-tab=leagues] :is(.otc-first-all,.otc-first-known .otl-tabs,.otc-first-league .ots-skel-bar,.otc-first-tab),:root:not([data-tab=leagues]) .otc-first-list{display:none}" +
    ":root[data-tab=leagues] .otc-first-league .otl-bar-line{min-height:0}" +
    // With two columns the way back stands beside "Switch league" (LeagueChooser.tsx), so
    // nothing is above the name.
    "@media(min-width:900px){.otc-first-all{display:none}}" +
    // The list stands as near its title as in the app (.ola).
    "@media(min-width:721px){:root[data-tab=leagues] .otc-first-league{margin-bottom:calc(var(--ot-space-3) - var(--ot-space-4))}}" +
    // An upright phone: no title over the tabs, which say it (league/styles.ts).
    "@media(max-width:640px),(max-width:720px) and (min-height:451px){" +
    ":root:not([data-tab=leagues]) .otc-first-league .otl-bar-line{position:absolute;width:1px;height:1px;min-height:0;overflow:hidden;clip-path:inset(50%)}" +
    ":root[data-tab=leagues] .otc-first-league .otl-bar-line{position:static}" +
    ":root:not([data-tab=leagues],[data-several]) .otc-first-league{margin-bottom:calc(-1*var(--ot-space-4) - var(--ot-space-1))}}" +
    "@media(max-width:520px){:root:not([data-tab=leagues],[data-several]) .otc-first-league{margin-bottom:calc(-1*var(--ot-space-3) - var(--ot-space-1))}}";

/** The league's line before its words (site/first-screen.tsx). */
const LINE_CSS = ".otc-first-line .ots-skel-bar{flex:none;width:46%}";

/** What only the first screen needs: no inset of the holder's own, shapes shown at once (the
 * app's own shapes too, while it takes over), and the words later, under the shapes. */
export const FIRST_CSS =
    ".otc-boot[data-first]{padding:0;width:100%;font:inherit}" +
    '.otc-boot[data-first] :is(h1,.ot-brand-name){font-family:"Barlow First","Barlow Condensed Fallback",sans-serif}' +
    ".otc-boot-say{padding:0 24px 24px;text-align:center}" +
    ".otc-boot[data-first] .otc-boot-first{animation-delay:4s}" +
    ".otc-boot .ot-theme-toggle{visibility:hidden}" +
    // Heard before the page's code is here (boot-guard.js).
    ".otc-boot button[data-pressed]{opacity:.7}" +
    // As tall as the sentence that will stand there (.ots-skel .ots-status).
    ".ots-skel .otc-first-say{margin:0;font-size:var(--ot-text-base)}" +
    ":root:not([data-known]) .otc-first-known,:root[data-known] .otc-first-new{display:none}" +
    `@media(prefers-color-scheme:light){:root:not([data-theme=dark]) .otc-boot${LIGHT_MARK}}` +
    `:root[data-theme=light] .otc-boot${LIGHT_MARK}` +
    ":root{--skel-wait:0ms}";

/** A picture is fetched only where it is on screen: a browser with a draft saved never sees
 * the front page's, and must not pay for it. */
const lazy = (html) => html.replace(/<img /g, '<img loading="lazy" ');

/** No form works before the page's code is here: sent by the browser itself, the front page's
 * access key would land in the address. */
const formless = (html) =>
    html.replace(/<(\/?)form\b/g, "<$1div").replaceAll('type="submit"', 'type="button"');

/** The page with its first screen in the holder. `drawn`: `{ html, css }`. */
export function withFirstScreen(page, drawn) {
    if (!page.includes(HOLDER)) return page;
    const css =
        withoutUnusedVars(usedCss(drawn.css, drawn.html)) +
        FIRST_CSS +
        (drawn.html.includes("otc-first-title") ? TITLE_CSS : "") +
        (drawn.html.includes("otc-first-line") ? LINE_CSS : "");
    // The headline font's file is named in the page's head already.
    return page
        .replace("</head>", () => `<style data-first-screen>${css}</style>\n</head>`)
        .replace(
            HOLDER,
            () =>
                `<otc-boot class="otc-boot" data-boot data-first>${lazy(drawn.html)}<div class="otc-boot-say">`,
        )
        .replace("</div></otc-boot></main>", "</div></div></otc-boot></main>");
}

/** Every first screen as HTML text, drawn from the pages' own components. */
export async function drawFirstScreens() {
    const { module } = await runnerImport(SOURCE, { configFile: false, logLevel: "error" });
    return Object.fromEntries(
        Object.entries(module.FIRST_SCREENS).map(([path, { view, css }]) => [
            path,
            { html: formless(render(view)), css },
        ]),
    );
}

export function firstScreenPlugin() {
    let drawn = null;
    return {
        name: "ontheclock-first-screen",
        async buildStart() {
            drawn = await drawFirstScreens();
        },
        transformIndexHtml: {
            // After the boot guard, whose holder it fills.
            order: "post",
            handler: (html, context) => {
                const screen = drawn?.[context.path];
                return screen === undefined ? html : withFirstScreen(html, screen);
            },
        },
    };
}
