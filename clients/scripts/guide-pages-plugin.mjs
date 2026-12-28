/**
 * The guide ends with a list of every page and what it answers, written here from each page's
 * own help.json (src/site/PageHelp.tsx), so a new page adds itself and the guide's own words
 * don't grow with it.
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const PAGE_LIST_MARK = "<!-- page-list -->";
const SRC = resolve(dirname(fileURLToPath(import.meta.url)), "../src");

/** Every page's help file: the folders' own, then the League page's tabs. */
function files() {
    const own = readdirSync(SRC, { withFileTypes: true })
        .filter((entry) => entry.isDirectory())
        .map((entry) => join(SRC, entry.name, "help.json"));
    const league = join(SRC, "league", "help");
    return [
        ...own,
        ...readdirSync(league)
            .sort()
            .map((name) => join(league, name)),
    ];
}

function read(path) {
    try {
        return JSON.parse(readFileSync(path, "utf8"));
    } catch (error) {
        if (error.code === "ENOENT") return null;
        throw error;
    }
}

const escaped = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

export function pageList() {
    const rows = files()
        .map(read)
        .filter((page) => page !== null)
        .map(
            (page) =>
                `<li><a href="${escaped(page.href)}">${escaped(page.name)}</a>: ${escaped(page.answers)}</li>`,
        );
    return `<ul>${rows.join("")}</ul>`;
}

export const withPageList = (html) => html.replace(PAGE_LIST_MARK, pageList);

export function guidePages() {
    return { name: "guide-pages", transformIndexHtml: (html) => withPageList(html) };
}
