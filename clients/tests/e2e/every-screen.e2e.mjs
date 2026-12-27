// Every screen people use, opened in a real Chromium and checked for what a small test of one
// component can't see (#1519):
//
// 1. in a Windows contrast theme, the chosen one of every group of choices looks different;
// 2. in a contrast theme, every bar and meter can still be seen;
// 3. one h1 and no skipped heading level, on the live draft page too;
// 4. no two boxes or menus on a page share a name;
// 5. This week and Lineup with games under way, and with the week over, pass the
//    accessibility rules and the target sizes.
//
// A new page needs one line in SCREENS.
//
//   npm run build:demo && npm run build:dashboard && node tests/e2e/every-screen.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit and the run stops after three minutes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, WAIT, check, lanes, pageProblems, serve } from "./audit.mjs";
import { lineupAdvice } from "./league-fixture.mjs";
import { answerAll, json, remember } from "./league-answers.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

const TOKEN = "k".repeat(24);
const BOARD = {
    season: "2027",
    standsInFor: null,
    unread: false,
    source: "madeup",
    teams: 12,
    ppr: 1,
    passTd: 4,
    superflex: false,
    listField: "adp_ppr",
    researchUsed: false,
    adpDays: 7,
    historyDays: 8,
    replacement: {},
    players: Array.from({ length: 16 }, (_, i) => ({
        playerId: `sleeper:${i + 1}`,
        name: `Player ${i + 1}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        points: 300 - i,
        value: 120 - i * 3,
        valueRank: i + 1,
        overallTier: Math.ceil((i + 1) / 4),
        positionTier: 1,
        adp: i + 1,
        adpGap: i === 1 ? 20 : 0,
        label: i === 1 ? "sleeper" : null,
        adpChange: i === 1 ? 6 : null,
        injury: null,
    })),
};
const ACCOUNT = {
    name: "jake",
    signIn: "google",
    email: "jake@example.com",
    createdAt: "2026-12-01T10:00:00Z",
    lastSeenAt: "2026-12-14T22:00:00Z",
    sessions: [
        { kind: "web", createdAt: "2026-12-14T22:00:00Z", expiresAt: "2027-01-13T22:00:00Z" },
    ],
    kept: [{ what: "ESPN leagues read for waiver advice", count: 2 }],
};
const DYNASTY = {
    format: "1qb",
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "ppr startups 2021-2024",
    players: Array.from({ length: 12 }, (_, i) => ({
        playerId: `p${i}`,
        name: `Player Number ${i}`,
        position: ["QB", "RB", "WR", "TE"][i % 4],
        team: "KC",
        place: i + 1,
        value: 300 - i * 20,
    })),
    picks: [{ round: 1, slot: null, value: 100 }],
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
};
const scoreboard = readFileSync(
    join(root, "../backend/src/ontheclock/showcase/scoreboard.json"),
    "utf8",
);

/** The players' and teams' pictures come from two servers: nothing here goes to them. */
const noPictures = (page) =>
    page.route(/^https:\/\/(sleepercdn\.com|a\.espncdn\.com)\//, (route) => route.abort());

/** The pages' own server calls, answered: the League pages' answers, and these on top. */
async function answers(page) {
    await answerAll(page, false);
    await noPictures(page);
    await page.route("**/api/v1/board?**", (route) => json(route, BOARD));
    await page.route("**/api/v1/board/notes", (route) => json(route, []));
    await page.route("**/api/v1/account", (route) => json(route, ACCOUNT));
    await page.route("**/api/v1/dynasty/**", (route) => json(route, DYNASTY));
    await page.route("**/api/v1/rewind", (route) => json(route, ["2025"]));
    await page.route("**/api/v1/stats", (route) =>
        route.fulfill({ contentType: "application/json", body: scoreboard }),
    );
}

/** The League page's pages: its buttons, and the ones behind More. */
const TABS = [
    ["This week", null],
    ["Waivers", null],
    ["Lineup", "Best lineup"],
    ["Trades", null],
    ["More", null],
    ["Standings", null],
    ["Weeks ahead", null],
    ["Playoff odds", null],
    ["Power rankings", null],
    ["Luck", null],
    ["Rivalries", null],
    ["Trades and pickups", "League leaderboard"],
    ["What if", null],
    ["Lineup regret", "Points left on the bench"],
    ["Season recap", null],
    ["Week recap", "Awards"],
    ["Managers", null],
    ["Draft vs reality", null],
];

async function openTab(page, label) {
    const bar = page.getByRole("group", { name: "Section" });
    const direct = bar.getByRole("button", { name: label, exact: true });
    if ((await direct.count()) > 0) return direct.click();
    await bar.getByRole("button", { name: "More", exact: true }).click();
    if (label !== "More") await page.getByRole("button", { name: label, exact: true }).click();
}

/** Choices that show only once something is pressed: pressed here, so they are looked at. */
const PRESS = {
    "Weeks ahead": (page) => page.locator(".otl-wk-list summary").first().click(),
    Lineup: async (page) => {
        const fold = page.locator("details.otl-any");
        await fold.locator("summary").click();
        await fold.locator(".otl-any-faces button").first().click();
    },
    "Playoff odds": (page) => page.locator(".otl-legend button").first().click(),
    Luck: (page) => page.locator(".otl-luckpick button").first().click(),
};

const leagueTab = ([label, heading]) => ({
    name: `League, ${label}`,
    path: "/app/league/",
    async act(page) {
        await remember(page);
        await openTab(page, label);
        if (heading !== null) await page.getByRole("heading", { name: heading }).first().waitFor();
        await PRESS[label]?.(page);
    },
});

const SCREENS = [
    ...[
        "board",
        "practice",
        "dynasty",
        "keepers",
        "cheatsheet",
        "scouting",
        "stats",
        "strategies",
        "rewind",
        "account",
        "new",
        "guide",
        "privacy",
        "terms",
    ].map((page) => ({ name: page, path: `/app/${page}/` })),
    { name: "front page", path: "/app/" },
    // Either name of a view: PR 1956 shortens the first two.
    ...[/^Bargains( & overpriced)?$/, /^(Movers|Moving up & down)$/, /^My notes$/].map((view) => ({
        name: `board, ${view.source}`,
        path: "/app/board/",
        act: (page) => page.getByRole("button", { name: view }).click(),
    })),
    {
        name: "dynasty, check a trade",
        path: "/app/dynasty/",
        act: (page) => page.getByRole("button", { name: "Check a trade" }).click(),
    },
    ...TABS.map(leagueTab),
    // The panel is no page of its own, so it has no h1 to count.
    ...["advice", "odds", "opponents"].map((tab) => ({
        name: `draft panel, ${tab}`,
        path: `/index.html?state=mine&tab=${tab}&frozen=1`,
        panel: true,
    })),
];

/** Waits for the page to have what it asked for, and for fades and slides to end. */
async function settled(page) {
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => {
        for (const fade of document.getAnimations())
            if (fade.effect?.getComputedTiming().endTime < 5_000) fade.finish();
    });
    await page.waitForTimeout(150);
}

/** 1: in each group of choices, the chosen one's backgrounds and borders are its own. */
function chosenProblems() {
    const CHOSEN = [
        '[aria-pressed="true"]',
        '[aria-selected="true"]',
        '[aria-checked="true"]',
        '[aria-current]:not([aria-current="false"])',
        "input[type=radio]:checked",
    ];
    const shown = (e) => e.getBoundingClientRect().width > 0 && e.checkVisibility();
    const clear = (color) => color === "transparent" || /^rgba\(.*, 0\)$/.test(color);
    // What is seen behind an element: a see-through box shows what is under it.
    const under = (e) => {
        for (let at = e; at !== null; at = at.parentElement) {
            const color = globalThis.getComputedStyle(at).backgroundColor;
            if (!clear(color)) return color;
        }
        return "page";
    };
    const paint = (e, part) => {
        const s = globalThis.getComputedStyle(e, part);
        if (part !== null && (s.content === "none" || s.display === "none")) return "";
        const bg = clear(s.backgroundColor) ? under(e) : s.backgroundColor;
        const edges = ["Top", "Right", "Bottom", "Left"].map((side) => {
            const color = s[`border${side}Color`];
            const none = s[`border${side}Style`] === "none" || s[`border${side}Width`] === "0px";
            return none || clear(color) || color === bg
                ? "-"
                : `${s[`border${side}Width`]} ${color}`;
        });
        const line = s.outlineStyle === "none" ? "-" : `${s.outlineWidth} ${s.outlineColor}`;
        return `${bg} ${edges.join(" ")} ${line}`;
    };
    const look = (e) =>
        [e, ...e.querySelectorAll("*:not(img):not(svg *)")]
            .flatMap((part) => [paint(part, null), paint(part, "::before"), paint(part, "::after")])
            .join("|");
    // A radio is seen by its own dot, unless it is hidden and its label stands for it.
    const face = (e) => (e.matches("input[type=radio]") ? (e.closest("label") ?? e) : e);
    const dot = (e) => {
        if (!e.matches("input[type=radio]")) return false;
        const s = globalThis.getComputedStyle(e);
        const box = e.getBoundingClientRect();
        return s.appearance !== "none" && s.opacity !== "0" && box.width > 8;
    };
    /** The others of the group: the nearest box around it that holds one not chosen. */
    const others = (e, selector) => {
        const radio = e.matches("input[type=radio]");
        const attribute = /\[(aria-\w+)/.exec(selector)?.[1];
        const same = radio
            ? `input[type=radio][name="${e.name}"]:not(:checked)`
            : attribute === "aria-current"
              ? `${e.tagName}:not([aria-current]), ${e.tagName}[aria-current="false"]`
              : `[${attribute}="false"]`;
        for (let box = e.parentElement, up = 0; box !== null && up < 4; up += 1) {
            const found = [...box.querySelectorAll(same)].filter((one) => shown(face(one)));
            if (found.length > 0) return found;
            box = box.parentElement;
        }
        return [];
    };
    return CHOSEN.flatMap((selector) =>
        [...document.querySelectorAll(selector)]
            .filter((e) => shown(face(e)) && !dot(e))
            .flatMap((e) => {
                const mine = look(face(e));
                const twin = others(e, selector).find((other) => look(face(other)) === mine);
                const words = (one) => face(one).textContent.trim().slice(0, 30);
                return twin === undefined
                    ? []
                    : [`chosen: "${words(e)}" looks like "${words(twin)}" (${selector})`];
            }),
    );
}

/** 2: a bar or meter (no words in it) has a fill or an edge that isn't the page's. */
function barProblems() {
    const clear = (color) => color === "transparent" || /^rgba\(.*, 0\)$/.test(color);
    const page = globalThis.getComputedStyle(document.body).backgroundColor;
    const seen = (e) => {
        if (e.getBoundingClientRect().width === 0) return false;
        const s = globalThis.getComputedStyle(e);
        if (!clear(s.backgroundColor) && s.backgroundColor !== page) return true;
        return ["Top", "Right", "Bottom", "Left"].some(
            (side) =>
                s[`border${side}Style`] !== "none" &&
                s[`border${side}Width`] !== "0px" &&
                !clear(s[`border${side}Color`]) &&
                s[`border${side}Color`] !== page,
        );
    };
    return [...document.querySelectorAll("body [class]")]
        .filter((e) => [...e.classList].some((name) => /(bar|meter|track)$/.test(name)))
        .filter((e) => {
            const box = e.getBoundingClientRect();
            return box.width > 8 && box.height > 0 && box.height <= 40 && e.checkVisibility();
        })
        .filter((e) => e.textContent.trim() === "")
        .filter((e) => ![e, ...e.querySelectorAll("*")].some(seen))
        .map((e) => `bar: .${[...e.classList].join(".")} can't be seen`);
}

/** 3: one h1, and no level skipped on the way down. */
function titleProblems() {
    const levels = [...document.querySelectorAll("h1, h2, h3, h4, h5, h6, [role=heading]")]
        .filter((h) => h.checkVisibility())
        .map((h) => ({
            level: Number(h.getAttribute("aria-level") ?? h.tagName.slice(1)),
            words: h.textContent.trim().slice(0, 30),
        }));
    const first = levels.filter(({ level }) => level === 1).length;
    const skipped = levels.filter(({ level }, i) => i > 0 && level > levels[i - 1].level + 1);
    return [
        ...(first === 1 ? [] : [`titles: ${first} h1 on the page`]),
        ...skipped.map((h) => `titles: "${h.words}" is an h${h.level} that skips a level`),
    ];
}

/** 4: no two visible boxes or menus go by the same name. */
function nameProblems() {
    const text = (node) => {
        const copy = node.cloneNode(true);
        for (const inner of copy.querySelectorAll("select, textarea, input")) inner.remove();
        return copy.textContent.trim();
    };
    const name = (box) => {
        const by = box.getAttribute("aria-labelledby");
        if (by !== null)
            return by
                .split(/\s+/)
                .map((id) => document.getElementById(id)?.textContent.trim() ?? "")
                .join(" ");
        return (
            box.getAttribute("aria-label") ??
            (box.labels?.length > 0 ? text(box.labels[0]) : null) ??
            box.getAttribute("placeholder") ??
            box.getAttribute("title") ??
            ""
        );
    };
    const names = [
        ...document.querySelectorAll(
            "select, textarea, input:not([type=hidden], [type=radio], [type=checkbox], [type=button], [type=submit])",
        ),
    ]
        .filter((box) => box.getBoundingClientRect().width > 0 && box.checkVisibility())
        .map(name);
    const twice = names.filter((one, i) => one !== "" && names.indexOf(one) !== i);
    return [...new Set(twice)].map((one) => `names: two fields are called "${one}"`);
}

async function look(browser, bases, screen, device, scheme, forced) {
    const where = `${screen.name} (${scheme}, ${device === PHONE ? "phone" : "desktop"})`;
    const page = await browser.newPage({ ...device, colorScheme: scheme, forcedColors: forced });
    page.setDefaultTimeout(WAIT);
    try {
        await answers(page);
        await page.goto(`${screen.panel ? bases.demo : bases.dashboard}${screen.path}`);
        await screen.act?.(page);
        await settled(page);
        const found = [];
        if (forced === "active") {
            found.push(...(await page.evaluate(chosenProblems)));
            found.push(...(await page.evaluate(barProblems)));
        }
        if (!screen.panel) found.push(...(await page.evaluate(titleProblems)));
        found.push(...(await page.evaluate(nameProblems)));
        return [...new Set(found)].map((line) => `${where}: ${line}`);
    } catch (error) {
        return [`${where}: could not be opened: ${error.message}`];
    } finally {
        await page.close();
    }
}

/** 3 and 4 on the live draft page, which needs a server that keeps a draft going. */
async function liveDraft(browser) {
    const recorded = JSON.parse(
        readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
    ).filter((message) => message.type !== "report");
    const feed = `espn-${"e".repeat(32)}`;
    const mine = {
        feeds: [{ feedId: feed, leagueName: "Work League", teams: 12, slot: 2, picks: 1 }],
    };
    const { server } = standInServer(recorded, {
        staticDir: join(root, "dist/dashboard"),
        mine: { body: mine, token: TOKEN },
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const found = [];
    try {
        for (const [device, forced] of [
            [DESKTOP, "active"],
            [PHONE, "none"],
        ]) {
            const where = `live draft (${device === PHONE ? "phone" : "desktop"})`;
            const page = await browser.newPage({ ...device, forcedColors: forced });
            page.setDefaultTimeout(WAIT);
            await noPictures(page);
            await page.addInitScript(
                (token) =>
                    globalThis.localStorage.setItem(
                        "ontheclock.dashboard.v1",
                        JSON.stringify({ token, draftId: null, slots: {} }),
                    ),
                TOKEN,
            );
            await page.goto(`http://127.0.0.1:${server.address().port}/`);
            await page.getByRole("button", { name: /Work League/ }).click();
            await page.getByLabel("Best pick now").waitFor();
            await page.waitForTimeout(400);
            const lines = [
                ...(await page.evaluate(titleProblems)),
                ...(await page.evaluate(nameProblems)),
                ...(forced === "active"
                    ? [
                          ...(await page.evaluate(chosenProblems)),
                          ...(await page.evaluate(barProblems)),
                      ]
                    : []),
            ];
            found.push(...lines.map((line) => `${where}: ${line}`));
            await page.close();
        }
    } finally {
        server.closeAllConnections();
        server.close();
    }
    return found;
}

const live = (left, opponentLeft, points) => ({
    points,
    opponentPoints: 85.4,
    left,
    opponentLeft,
    rough: false,
    unscored: false,
    ended: false,
    known: true,
    asOf: null,
});
/** A Sunday with games on, and the same week once it is over. */
const SUNDAYS = [
    ["games under way", "live", { ...lineupAdvice(), live: live(3, 2, 61.4) }],
    [
        "week over",
        "final",
        {
            ...lineupAdvice(),
            holes: [],
            changes: [],
            upside: null,
            closeCalls: [],
            oddsIfTheyFix: null,
            live: live(0, 0, 121.6),
            // An empty spot can still be filled, so a finished week has nobody missing.
            best: lineupAdvice().best.map((spot) => ({
                ...spot,
                player: spot.player ?? lineupAdvice().best[0].player,
            })),
        },
    ],
];

/** 5: the usual accessibility rules on those two, on a phone and a laptop. */
async function sunday(browser, base, [what, stage, advice], label, device, scheme) {
    const where = `${label}, ${what} (${scheme}, ${device === PHONE ? "phone" : "desktop"})`;
    const page = await browser.newPage({ ...device, colorScheme: scheme });
    page.setDefaultTimeout(WAIT);
    try {
        await answers(page);
        await page.route(/\/sleeper\/leagues\/\d+\/lineup(\?|$)/, (route) => json(route, advice));
        await page.goto(`${base}/app/league/`);
        await remember(page);
        await openTab(page, label);
        await page.locator(`.otl-match[data-stage="${stage}"]`).first().waitFor();
        await settled(page);
        return (await pageProblems(page, null, device)).map((line) => `${where}: ${line}`);
    } catch (error) {
        return [`${where}: could not be opened: ${error.message}`];
    } finally {
        await page.close();
    }
}

async function main() {
    const demo = await serve(join(root, "dist/demo"));
    const dashboard = await serve(join(root, "dist/dashboard"), "/app");
    const bases = {
        demo: `http://127.0.0.1:${demo.address().port}`,
        dashboard: `http://127.0.0.1:${dashboard.address().port}`,
    };
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch(executablePath ? { executablePath } : {});
    try {
        const lane = lanes(4);
        const jobs = [];
        for (const screen of SCREENS)
            for (const [device, scheme, forced] of [
                [DESKTOP, "light", "active"],
                [DESKTOP, "dark", "active"],
                [PHONE, "light", "active"],
            ])
                jobs.push(lane(() => look(browser, bases, screen, device, scheme, forced)));
        for (const state of SUNDAYS)
            for (const label of ["This week", "Lineup"])
                for (const [device, scheme] of [
                    [PHONE, "dark"],
                    [DESKTOP, "light"],
                ])
                    jobs.push(
                        lane(() => sunday(browser, bases.dashboard, state, label, device, scheme)),
                    );
        jobs.push(lane(() => liveDraft(browser)));
        const problems = (await Promise.all(jobs)).flat();
        check(
            problems.length === 0,
            `${SCREENS.length + 5} screens pass${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        demo.close();
        dashboard.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
