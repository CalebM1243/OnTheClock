// A Vite plugin for the dashboard build: puts the small script that asks for a page's first
// answers (src/site/early-start.ts) ahead of the page's own code, `async`, so it runs as soon
// as it is here instead of waiting its turn behind a script thirty times its size.

/** The built file called `name` and everything it loads, itself first. `later`: also what it
 * loads only when it is needed (the More pages, the draft page behind the front door). */
export function files(bundle, name, later = false) {
    const chunk = Object.values(bundle).find((one) => one.type === "chunk" && one.name === name);
    if (chunk === undefined) return [];
    const found = [chunk.fileName];
    for (const file of found) {
        const { imports = [], dynamicImports = [] } = bundle[file] ?? {};
        for (const next of later ? [...imports, ...dynamicImports] : imports)
            if (!found.includes(next)) found.push(next);
    }
    return found;
}

/** Drawn only on request, or only for a stranger: not worth fetching ahead. */
const NOT_AHEAD = /^assets\/(sheets|open|FrontPage)-/;

/** The bar's pages by their name in the build, and whether a page's parts are fetched ahead
 * too: This week and the draft page with theirs, the other three as they open. */
const NEXT = { league: true, main: true, board: false, stats: false, account: false };

/** `next.json`: the files of the bottom bar's pages (src/site/early-start.ts). */
export function nextPages(bundle) {
    return Object.fromEntries(
        Object.entries(NEXT).map(([page, later]) => [
            page,
            files(bundle, page, later).filter((file) => !NOT_AHEAD.test(file)),
        ]),
    );
}

/** The pages under More: each tab's script, by its name (src/league/more-pages.ts). */
const MORE_PARTS = {
    "nfl-games": "NflGames",
    defenses: "Allowed",
    players: "AllPlayers",
    "whos-left": "WhosLeft",
    "league-rules": "LeagueRules",
    "all-rosters": "AllRosters",
    "week-by-week": "MovesPanel",
    standings: "StandingsTab",
    "weeks-ahead": "WeeksAhead",
    odds: "Odds",
    power: "PowerRankings",
    luck: "LuckTab",
    rivalries: "RivalriesTab",
    "league-history": "LeagueHistory",
    "week-recap": "StoryTab",
    moves: "MovesPanel",
    whatif: "WhatIfTab",
    regret: "RegretTab",
    recap: "MovesPanel",
    managers: "MovesPanel",
    draft: "draft-tab",
    "dynasty-roster": "RosterTab",
};
/** What each of them asks for first (src/league/more-loader.tsx). */
const MORE_SHARED = ["more-pages", "more-styles"];

/** The pages with parts that load on their own (src/site/later.tsx): the script the page runs,
 * and its parts by the name the build gives them. A renamed part is changed here and in
 * src/site/early-start.ts. */
const PARTS = {
    "/league/index.html": {
        page: "league",
        parts: ["Lineup", "Waivers", "TradeAnalyzer", "AllLeagues"],
    },
    "/index.html": { page: "boot-app", parts: ["live-part"] },
};

/** What each part of the page at `path` needs that the page itself doesn't already load. */
export function pageParts(bundle, path) {
    const { page, parts } = PARTS[path] ?? { page: "", parts: [] };
    const own = new Set(files(bundle, page));
    const unread = (name) => files(bundle, name).filter((file) => !own.has(file));
    const named = parts.map((part) => [part, unread(part)]);
    // A page under More: its own script and what all of them share. The rest follows the
    // script, so this page's HTML doesn't name every file of eighteen pages.
    for (const [tab, name] of page === "league" ? Object.entries(MORE_PARTS) : []) {
        const first = [name, ...MORE_SHARED].flatMap((one) => unread(one).slice(0, 1));
        named.push([tab, first]);
    }
    return Object.fromEntries(named);
}

/** The parts the build made no script for: a file renamed and not here. */
export function partsNotBuilt(bundle, path) {
    const { page, parts } = PARTS[path] ?? { page: "", parts: [] };
    const more = page === "league" ? [...Object.values(MORE_PARTS), ...MORE_SHARED] : [];
    return [...new Set([...parts, ...more])].filter((name) => files(bundle, name).length === 0);
}

/** The page's parts, named on the early script: it asks at once for the one the page opens on. */
export function withParts(html, path, parts) {
    if (Object.keys(parts).length === 0) return html;
    const up = "../".repeat(path.split("/").filter(Boolean).length - 1) || "./";
    const named = Object.fromEntries(
        Object.entries(parts).map(([part, names]) => [part, names.map((name) => `${up}${name}`)]),
    );
    return html.replace(
        '<script type="module" async ',
        `<script type="module" async data-parts='${JSON.stringify(named)}' `,
    );
}

/** Plain pages: they ask the server for nothing (scripts/site-chrome-plugin.mjs). */
const ASKS_NOTHING = /^\/(guide|privacy|terms)\//;

/** The page with the script before its own module scripts. `names`: from the built folder. */
export function withEarlyStart(html, path, names) {
    const own = html.search(/<script type="module"/);
    if (own < 0 || names.length === 0 || ASKS_NOTHING.test(path)) return html;
    const up = "../".repeat(path.split("/").filter(Boolean).length - 1) || "./";
    const [first, ...rest] = names;
    const tags = [
        `<script type="module" async crossorigin src="${up}${first}"></script>`,
        ...rest.map((name) => `<link rel="modulepreload" crossorigin href="${up}${name}">`),
    ].join("\n");
    const later = rest.reduce(
        (text, name) =>
            text.replace(new RegExp(`\\n?\\s*<link rel="modulepreload"[^>]*${name}">`), ""),
        html.slice(own),
    );
    return `${html.slice(0, own)}${tags}\n${later}`;
}

/** The draft page's code, named on the page's first script (src/site/theme-init.js): for a
 * browser that has something saved it asks for the files at once, a round trip before the
 * page's own script would. A stranger's browser never fetches them. */
export function withFilesForKnown(html, path, names) {
    if (path !== "/index.html" || names.length === 0) return html;
    return html.replace("<script>", `<script data-files="${names.join(" ")}">`);
}

export function earlyStartPlugin() {
    return {
        name: "ontheclock-early-start",
        generateBundle(_options, bundle) {
            this.emitFile({
                type: "asset",
                fileName: "next.json",
                source: JSON.stringify(nextPages(bundle)),
            });
        },
        transformIndexHtml: {
            order: "post",
            handler: (html, { bundle, path }) => {
                if (bundle === undefined) return html;
                const lost = partsNotBuilt(bundle, path);
                if (lost.length > 0)
                    throw new Error(`early-start: no script is named ${lost.join(", ")}`);
                const page = withFilesForKnown(html, path, files(bundle, "boot-app"));
                const early = withEarlyStart(page, path, files(bundle, "early"));
                return withParts(early, path, pageParts(bundle, path));
            },
        },
    };
}
