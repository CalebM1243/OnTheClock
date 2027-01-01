// A Vite plugin for the dashboard build: what a search result, a link preview and a visitor
// without scripts get to see of the public pages (backend api/search.py lists them).
//
// * Each public page gets a description and link preview tags. The server adds the full
//   web address when it serves the page, so the address never stands in this repository.
// * The front page gets its own words in a <noscript>: some search engines and most
//   assistants never run scripts, and without it they find an empty page. The words are
//   taken from the front page's own code, so the two can't drift apart.
import { resolve } from "node:path";

import { runnerImport } from "vite";

import { readPages } from "./pages.mjs";

/** Each page's one or two sentences, from its own file (`page.json`, "description"; the
 * front page has its words in its index.html). A link to any page gets sent to a friend, so
 * each says what it is, and never anything about a person or their league. Under 160
 * characters: the rest is cut off. */
export const DESCRIPTIONS = Object.fromEntries(
    readPages()
        .filter((page) => page.description !== undefined)
        .map((page) => [`/${page.file}`, page.description]),
);

const FRONT = "/index.html";

/** The pictures a page names for itself (`sharePicture`, drawn by scripts/share-images.mjs),
 * with what each shows. */
const OWN_PICTURES = Object.fromEntries(
    readPages()
        .filter((page) => page.sharePicture !== undefined)
        .map((page) => [`/${page.file}`, page]),
);
const EVERY_PAGE = "built to help you win your league, beside the draft panel";

/** A link's picture: the page's own, or the one every page shares. */
function picture(path) {
    const own = OWN_PICTURES[path];
    const alt = own === undefined ? EVERY_PAGE : own.label;
    return [
        `<meta property="og:image" content="/app/${own?.sharePicture ?? "share.png"}" />`,
        '<meta property="og:image:width" content="1200" />',
        '<meta property="og:image:height" content="630" />',
        `<meta property="og:image:alt" content="Handcuff: ${escaped(alt)}." />`,
        '<meta name="twitter:card" content="summary_large_image" />',
    ];
}

const escaped = (text) =>
    text
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");

/** The page with its description and preview tags after its title. */
export function withDescription(html, path) {
    const text = DESCRIPTIONS[path];
    if (text === undefined) return html;
    return html.replace(/<title>([^<]*)<\/title>/, (title, name) =>
        [
            title,
            `<meta name="description" content="${escaped(text)}" />`,
            '<meta property="og:type" content="website" />',
            '<meta property="og:site_name" content="Handcuff" />',
            `<meta property="og:title" content="${name.trim().replaceAll('"', "&quot;")}" />`,
            `<meta property="og:description" content="${escaped(text)}" />`,
            ...picture(path),
        ].join("\n"),
    );
}

/** A page that is now a view of another (`opens` in its page.json), with scripts off: a
 * plain link to where it went. */
export function withOnward(html, path, pages = readPages()) {
    const page = pages.find((p) => p.opens !== undefined && `/${p.file}` === path);
    if (page === undefined) return html;
    const link = `<noscript><style>.otc-boot{display:none}</style><p><a href="${escaped(page.opens)}">${escaped(page.label)}</a></p></noscript>`;
    return html.replace("</body>", `${link}\n</body>`);
}

/** The front page in plain HTML, from the words its code shows. */
export function plainFront({ HEADLINE, LEDE, WORKS_WITH, LIMITS, RESULT, COVERS, ...front }) {
    const { championships, playoffs, qualifier, how } = RESULT;
    const covers = COVERS.map(({ title, text, number }) => {
        const extra = number === undefined ? "" : ` ${escaped(`${number.line} ${number.note}`)}`;
        return `<li><strong>${escaped(title)}.</strong> ${escaped(text)}${extra}</li>`;
    });
    return [
        "<noscript>",
        "<style>.otc-boot{display:none}.otc-plain{max-width:640px;margin:0 auto;padding:24px;font:16px/1.5 system-ui,sans-serif;color:CanvasText;background:Canvas}</style>",
        '<div class="otc-plain">',
        "<p>Handcuff</p>",
        `<h1>${escaped(HEADLINE)}</h1>`,
        `<p>${escaped(LEDE)} ${escaped(WORKS_WITH)}.</p>`,
        "<p>Handcuff needs JavaScript, which is off in this browser. Turn it on, then reload.</p>",
        `<p><strong>${escaped(`${championships.value} ${championships.label}`)}.</strong> ${escaped(championships.rates)}. ` +
            `${escaped(playoffs.title)}: ${escaped(`${playoffs.ours.value} ${playoffs.ours.label}, ${playoffs.without.value} ${playoffs.without.label}`)}. ` +
            `${escaped(qualifier)} <a href="${escaped(how.href)}">${escaped(how.label)}</a></p>`,
        `<h2>${escaped(front.FREE_TOOLS_TITLE)}</h2>`,
        `<p>${front.FREE_TOOLS.filter((tool) => !tool.results)
            .map((tool) => `<a href="${tool.href}">${escaped(tool.title)}</a>`)
            .join(" ")}</p>`,
        "<ul>",
        ...covers,
        "</ul>",
        `<p>${escaped(LIMITS)}</p>`,
        '<p><a href="guide/">Guide</a> <a href="privacy/">Privacy</a> <a href="terms/">Terms</a></p>',
        "</div>",
        "</noscript>",
    ].join("\n");
}

export async function frontWords() {
    const file = resolve(import.meta.dirname, "../src/dashboard/front/FrontPage.tsx");
    const { module } = await runnerImport(file, { configFile: false, logLevel: "error" });
    return module;
}

export function searchHeadPlugin() {
    return {
        name: "ontheclock-search-head",
        transformIndexHtml: {
            order: "post",
            handler: async (html, context) => {
                if (context.path !== FRONT)
                    return withOnward(withDescription(html, context.path), context.path);
                return html.replace("</body>", `${plainFront(await frontWords())}\n</body>`);
            },
        },
    };
}
