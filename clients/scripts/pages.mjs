// Every page under /app/ describes itself in one file, `src/dashboard/<page>/page.json`
// (docs/DESIGN-SYSTEM.md, "A new page"). The build reads them all here and stops on a page
// with no file or a wrong field, naming it.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import {
    everythingRows,
    footerRows,
    menuRows,
    reportRows,
    searchRows,
} from "../src/site/page-row-lists.mjs";

export const PAGES_ROOT = resolve(import.meta.dirname, "../src/dashboard");
export const SECTIONS = ["League", "Draft", "Prep", "How it did", "Guide"];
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

const text = (value) => typeof value === "string" && value !== "";
const order = (value) => Number.isInteger(value?.order);
const flag = (value) => typeof value === "boolean";

/** Each field and what it may hold. The first five are in every file (`null` for none):
 * the pages' own code imports them by name. */
const REQUIRED = {
    label: text,
    report: text,
    menu: (v) => v === null || (order(v) && (v.section === null || SECTIONS.includes(v.section))),
    footer: (v) => v === null || order(v),
    search: (v) => v === null || (order(v) && text(v.icon) && typeof v.words === "string"),
    everything: (v) => v === null || (GROUPS.includes(v.group) && text(v.line)),
};
const OPTIONAL = {
    id: text,
    description: (v) => text(v) && v.length <= 160,
    listed: (v) => order(v) && (v.when === undefined || v.when === "stats_public"),
    preview: flag,
    everything: (v) => v === null || (GROUPS.includes(v.group) && text(v.line)),
    /* Everything's line for the page (#2223, PR 2291, which makes it a required field). */
    everything: (v) => v === null || (text(v.group) && text(v.line)),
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
    for (const name of ["menu", "footer", "search", "listed"]) {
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
                fileName: "pages.json",
                source: JSON.stringify(serverList(readPages())),
            });
        },
    };
}

/** The modules under src/site that would read every page's file, and the rows each holds. */
const ROWS = {
    "page-menu-rows.ts": { MENU: menuRows, FOOTER: footerRows },
    "page-search-rows.ts": { SEARCH: searchRows },
    "page-report-rows.ts": { REPORTS: reportRows },
    "page-everything-rows.ts": { EVERYTHING: everythingRows },
};

/** One of them written out as short lists. */
export function rowsModule(name, pages = readPages()) {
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
            return Object.hasOwn(ROWS, name ?? "") ? rowsModule(name) : null;
        },
    };
}
