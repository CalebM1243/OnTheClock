// Every page under /app/ describes itself in one file, `src/dashboard/<page>/page.json`
// (docs/DESIGN-SYSTEM.md, "A new page"). The build reads them all here and stops on a page
// with no file or a wrong field, naming it.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import {
    everythingRows,
    relatedRows,
    footerRows,
    menuRows,
    moreRows,
    reportRows,
    searchRows,
} from "../src/site/page-row-lists.mjs";
import * as league from "../src/site/league-row-lists.mjs";

/** A page of the site's address, from its folder under src/dashboard. */
const addressOfFolder = (folder) => (folder === "" ? "/app/" : `/app/${folder}/`);

export const PAGES_ROOT = resolve(import.meta.dirname, "../src/dashboard");
/** The menu's groups, then "How it did": a group with its own row of links and no place in the
 * menu (src/ui/SiteNav.tsx). */
export const SECTIONS = ["League", "Draft", "Prep", "Players", "Guide", "How it did"];
/** Everything's groups (src/everything/entries.ts draws them in this order). */
export const GROUPS = [
    "This week",
    "Your league",
    "NFL",
    "Players",
    "Getting ready to draft",
    "For fun",
    "After the season",
];

/** The times of year a page's tile can stand under More (src/league/kickoff.ts, `timeOf`). */
export const WHEN = ["season", "january", "off", "august"];

const text = (value) => typeof value === "string" && value !== "";
const order = (value) => Number.isInteger(value?.order);
const flag = (value) => typeof value === "boolean";

/** Each field and what it may hold. The first five are in every file (`null` for none):
 * the pages' own code imports them by name. */
const REQUIRED = {
    label: text,
    report: text,
    /** `label`: a shorter name for the row of links, where the page's own is too long for it. */
    menu: (v) =>
        v === null ||
        (order(v) &&
            (v.section === null || SECTIONS.includes(v.section)) &&
            (v.label === undefined || text(v.label))),
    footer: (v) => v === null || order(v),
    search: (v) => v === null || (order(v) && text(v.icon) && typeof v.words === "string"),
    everything: (v) => v === null || (GROUPS.includes(v.group) && text(v.line)),
};
/** An address of the server's a page asks for first (src/site/early-start.ts): one of its own,
 * or a league's, whose number and person the early script fills in. */
const ask = (value) =>
    /^(\/api\/v1|\{league\})\/[\w/-]+(\{user\}|\?(\{mine\})?[\w%=&.,-]+)?$/.test(value);
const asks = (value) => Array.isArray(value) && value.length <= 4 && value.every(ask);

const OPTIONAL = {
    /** What the page asks the server for first, exactly as its code asks for it, so that it is
     * on its way before the code is here; tests/e2e/early-answers.e2e.mjs holds it true. */
    early: asks,
    id: text,
    description: (v) => text(v) && v.length <= 160,
    listed: (v) => order(v) && (v.when === undefined || v.when === "stats_public"),
    preview: flag,
    related: (v) => Array.isArray(v) && v.every((a) => /^\/app\/([a-z-]+\/)?$/.test(a)),
    /** Its tile under More of the League page, and the times of year it is there. */
    more: (v) =>
        order(v) &&
        Array.isArray(v.when) &&
        v.when.length > 0 &&
        v.when.every((w) => WHEN.includes(w)),
    /** Opens without an account; tests/e2e/open-pages.e2e.mjs holds it true. */
    open: flag,
    sharePicture: (v) => /^share-[a-z-]+\.png$/.test(v),
    /** This page is now a view of another: its address sends the visitor there
     * (src/site/opens.ts), and it has no tile of its own. */
    opens: (v) => /^\/app\/[a-z-]+\/(\?view=[a-z]+)?$/.test(v),
    checks: (v) => Object.entries(v).every(([k, on]) => ["phone", "a11y"].includes(k) && flag(on)),
};

function wrong(page, file) {
    for (const [name, fits] of Object.entries(REQUIRED))
        if (!(name in page) || !fits(page[name])) throw new Error(`${file}: wrong "${name}"`);
    for (const [name, value] of Object.entries(page)) {
        if (name in REQUIRED) continue;
        if (!OPTIONAL[name]?.(value)) throw new Error(`${file}: wrong "${name}"`);
    }
}

function read(root, folder) {
    const file = join(root, folder, "page.json");
    if (!existsSync(file)) throw new Error(`${file} is missing: every page describes itself`);
    const page = JSON.parse(readFileSync(file, "utf8"));
    wrong(page, file);
    const at = folder === "" ? "" : `${folder}/`;
    return {
        ...page,
        id: page.id ?? folder,
        folder,
        address: `/app/${at}`,
        file: `${at}index.html`,
    };
}

/** No two pages may claim one place in the menu, the footer, the search or the sitemap. */
function distinct(pages) {
    for (const name of ["menu", "footer", "search", "listed", "more"]) {
        const taken = new Map();
        for (const page of pages) {
            const at = page[name]?.order;
            if (at === undefined) continue;
            if (taken.has(at))
                throw new Error(`"${name}" order ${at}: both ${taken.get(at)} and ${page.id}`);
            taken.set(at, page.id);
        }
    }
}

/** Every page: each folder with an `index.html`, the front one first. */
export function readPages(root = PAGES_ROOT) {
    const folders = readdirSync(root, { withFileTypes: true })
        .filter((e) => e.isDirectory() && existsSync(join(root, e.name, "index.html")))
        .map((e) => e.name)
        .sort();
    const pages = ["", ...folders].map((folder) => read(root, folder));
    distinct(pages);
    return pages;
}

/** The build's inputs: the front page is `main`, each other page its folder's name. */
export const pageInputs = (root = PAGES_ROOT) =>
    Object.fromEntries(readPages(root).map((p) => [p.folder || "main", resolve(root, p.file)]));

/** The pages a browser check walks, as paths under the built folder. */
export const checkedPages = (check, root = PAGES_ROOT) =>
    readPages(root)
        .filter((p) => p.checks?.[check] !== false)
        .map((p) => p.address.slice("/app".length));

/** What the server needs of them (backend `ontheclock/pages.py`). */
export const serverList = (pages) =>
    pages.map((p) => ({
        id: p.id,
        file: p.file,
        report: p.report,
        listed: p.listed ?? null,
        preview: p.description !== undefined && p.preview !== false,
    }));

export function pageListPlugin() {
    return {
        ...pageRowsPlugin(),
        name: "ontheclock-page-list",
        generateBundle() {
            this.emitFile({
                type: "asset",
                fileName: "league-pages.json",
                source: JSON.stringify(league.nameRows(readLeaguePages())),
            });
            this.emitFile({
                type: "asset",
                fileName: "pages.json",
                source: JSON.stringify(serverList(readPages())),
            });
        },
    };
}

export const LEAGUE_ROOT = resolve(import.meta.dirname, "../src/league/pages");

/** The groups of More's tiles, as src/league/more-layout.ts draws them. */
export const LEAGUE_SECTIONS = [
    "Your team",
    "Players and the NFL",
    "The league",
    "The season so far",
    "Look back",
    "Rules and settings",
];

/** What a League page's file may hold under each name; every name is in every file. */
const nullable = (fits) => (v) => v === null || fits(v);
const LEAGUE_FIELDS = {
    id: text,
    label: text,
    needsOpponents: flag,
    order: nullable(Number.isInteger),
    group: nullable((v) => ["now", "race", "back"].includes(v)),
    about: nullable(text),
    section: (v) => LEAGUE_SECTIONS.includes(v),
    icon: nullable(text),
    search: nullable(
        (v) => order(v) && [v.icon, v.group, v.line].every(text) && GROUPS.includes(v.group),
    ),
    linked: flag,
    on: (v) => ["all", "not-yahoo", "sleeper"].includes(v),
    what: text,
    before: nullable(text),
};
/** The pages "See also" offers at a League page's foot: League pages by id, and pages outside
 * by address. */
const LEAGUE_RELATED = (v) => Array.isArray(v) && v.length <= 3 && v.every(text);
/** The four tabs, which a list may name too. */
const LEAGUE_TABS = ["week", "lineup", "waivers", "trade"];

/** Each name in a League page's list is a page that is there, and not the page itself. */
function leagueLinksExist(pages, root) {
    const ids = new Set([...LEAGUE_TABS, ...pages.map((p) => p.id)]);
    const outside = new Set(readPages().map((p) => addressOfFolder(p.folder)));
    for (const page of pages)
        for (const name of page.related ?? []) {
            const there = name.startsWith("/") ? outside.has(name) : ids.has(name);
            if (!there || name === page.id)
                throw new Error(`${join(root, `${page.key}.json`)}: no page to link, "${name}"`);
        }
}

/** Every page under More of the League page, from its file in src/league/pages. */
export function readLeaguePages(root = LEAGUE_ROOT) {
    const pages = readdirSync(root)
        .filter((name) => name.endsWith(".json"))
        .sort()
        .map((name) => {
            const file = join(root, name);
            const page = JSON.parse(readFileSync(file, "utf8"));
            for (const [field, fits] of Object.entries(LEAGUE_FIELDS))
                if (!(field in page) || !fits(page[field]))
                    throw new Error(`${file}: wrong "${field}"`);
            if ("related" in page && !LEAGUE_RELATED(page.related))
                throw new Error(`${file}: wrong "related"`);
            for (const field of Object.keys(page))
                if (
                    field === "early"
                        ? !asks(page.early)
                        : !(field in LEAGUE_FIELDS) && field !== "related"
                )
                    throw new Error(`${file}: wrong "${field}"`);
            const key = name.slice(0, -".json".length);
            const code = join(root, `${key}.ts`);
            if (!existsSync(code)) throw new Error(`${code} is missing: the page's code`);
            return { ...page, key };
        });
    leagueLinksExist(pages, root);
    for (const [name, at] of [
        ["order", (p) => p.order],
        ["search order", (p) => p.search?.order],
        ["id", (p) => p.id],
    ]) {
        const taken = new Map();
        for (const page of pages) {
            const value = at(page);
            if (value === undefined || value === null) continue;
            if (taken.has(value))
                throw new Error(`"${name}" ${value}: both ${taken.get(value)} and ${page.key}`);
            taken.set(value, page.key);
        }
    }
    return pages;
}

/** The script each page under More fetches, by its id: what its `.ts` file imports. */
export const leagueScripts = (root = LEAGUE_ROOT) =>
    Object.fromEntries(
        readLeaguePages(root).map((page) => {
            const code = readFileSync(join(root, `${page.key}.ts`), "utf8");
            const [, script] = /import\("\.\.\/([\w-]+)"\)/.exec(code) ?? [];
            if (!script) throw new Error(`${page.key}.ts loads no script`);
            return [page.id, script];
        }),
    );

/** What each page under More asks for first, by its id. */
export const leagueAsks = (root = LEAGUE_ROOT) =>
    Object.fromEntries(
        readLeaguePages(root)
            .filter((page) => page.early !== undefined)
            .map((page) => [page.id, page.early]),
    );

/** The same for the lists of the League page's own files. */
const LEAGUE_ROWS = {
    "league-meta-rows.ts": ["META", league.metaRows],
    "league-list-rows.ts": ["LIST", league.listRows],
    "league-search-rows.ts": ["LEAGUE_SEARCH", league.searchRows],
    "league-what-rows.ts": ["WHAT", league.whatRows],
    "league-before-rows.ts": ["WILL_SHOW", league.beforeRows],
    "league-link-rows.ts": ["LINKED", league.linkRows],
    "league-name-rows.ts": ["NAMES", league.nameRows],
    "league-related-rows.ts": ["LEAGUE_RELATED", league.relatedRows],
};

/** The modules under src/site that would read every page's file, and the rows each holds. */
const ROWS = {
    "page-menu-rows.ts": { MENU: menuRows, FOOTER: footerRows },
    "page-search-rows.ts": { SEARCH: searchRows },
    "page-report-rows.ts": { REPORTS: reportRows },
    "page-everything-rows.ts": { EVERYTHING: everythingRows },
    "page-related-rows.ts": { RELATED: relatedRows },
    "page-more-rows.ts": { BESIDE: moreRows },
};

/** One of them written out as short lists. */
export function rowsModule(name, pages) {
    if (Object.hasOwn(LEAGUE_ROWS, name)) {
        const [key, rows] = LEAGUE_ROWS[name];
        return `export const ${key} = ${JSON.stringify(rows(pages ?? readLeaguePages()))};`;
    }
    pages ??= readPages();
    const list = [...pages].sort((a, b) => (a.folder < b.folder ? -1 : 1));
    return Object.entries(ROWS[name])
        .map(([key, rows]) => `export const ${key} = ${JSON.stringify(rows(list))};`)
        .join("\n");
}

export function pageRowsPlugin() {
    return {
        name: "ontheclock-page-rows",
        load(id) {
            const [, name] = /\/src\/site\/([^/]+)$/.exec(id.replaceAll("\\", "/")) ?? [];
            const ours = Object.hasOwn(ROWS, name ?? "") || Object.hasOwn(LEAGUE_ROWS, name ?? "");
            return ours ? rowsModule(name) : null;
        },
    };
}
