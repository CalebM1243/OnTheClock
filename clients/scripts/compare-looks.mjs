/**
 * Every page a change moved: builds the site at two versions, photographs each page of
 * both with the same made-up answers, and lists the pages whose pictures differ.
 *
 *   npm run compare:looks -- <before> [<after>] [--out <folder>] [--only <part of a name>]
 *
 * `before` and `after` are git refs; without `after` (or with `.`) it is the working tree.
 * The pages, the answers and the server are those of `after`, so a new field is not a
 * change. Open `index.html` in the folder. It is a tool to look with, not a check: a
 * wanted change is a difference too. Nothing reaches the internet.
 */
import { execFileSync, spawn } from "node:child_process";
import {
    copyFileSync,
    existsSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    rmSync,
    symlinkSync,
    writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { changedFirst, differences, line } from "./looks-diff.mjs";

const clients = fileURLToPath(new URL("..", import.meta.url));
const repo = resolve(clients, "..");
/** A color may differ by this much (of 255) before a pixel counts as changed. */
const LIMIT = 12;
const AT_ONCE = 4;
/** How often a page must differ before it is listed. */
const TAKES = 3;
const PAGE_MS = 20_000;
const WHOLE_RUN_MS = 20 * 60_000;
/** A Wednesday in season, so both versions say the same day and the same "ago". */
const NOW = Date.parse("2026-12-16T18:00:00Z");
const DEVICES = {
    phone: { viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true },
    laptop: { viewport: { width: 1366, height: 768 } },
};
const SCHEMES = ["light", "dark"];
const SQUARE =
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#888"/></svg>';

const git = (...args) => execFileSync("git", ["-C", repo, ...args], { maxBuffer: 1 << 29 });

function options(argv) {
    const refs = [];
    const found = { out: join(tmpdir(), "looks"), only: undefined };
    for (let i = 0; i < argv.length; i += 1) {
        if (argv[i] === "--out") found.out = argv[(i += 1)];
        else if (argv[i] === "--only") found.only = argv[(i += 1)];
        else refs.push(argv[i]);
    }
    if (refs.length < 1 || refs.length > 2 || found.out === undefined)
        throw new Error("usage: npm run compare:looks -- <before> [<after>] [--out <folder>]");
    // npm runs this in clients/; a folder is meant from where the person typed.
    found.out = resolve(process.env.INIT_CWD ?? ".", found.out);
    return { ...found, before: refs[0], after: refs[1] ?? "." };
}

/** The repository as it is at `ref` ("." for the working tree), copied into `folder`. */
function checkOut(ref, folder) {
    mkdirSync(folder, { recursive: true });
    if (ref === ".") {
        const listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard");
        for (const file of listed.toString().split("\0")) {
            if (file === "" || !existsSync(join(repo, file))) continue;
            mkdirSync(dirname(join(folder, file)), { recursive: true });
            copyFileSync(join(repo, file), join(folder, file));
        }
        return;
    }
    const tar = join(folder, "..", "ref.tar");
    git("archive", "--format=tar", `--output=${tar}`, ref);
    execFileSync("tar", ["-xf", tar, "-C", folder]);
    rmSync(tar);
}

const run = (command, args, cwd) =>
    new Promise((done, fail) => {
        const child = spawn(command, args, { cwd, stdio: ["ignore", "pipe", "pipe"] });
        let said = "";
        child.stdout.on("data", (text) => (said += text));
        child.stderr.on("data", (text) => (said += text));
        child.on("error", fail);
        child.on("close", (code) =>
            code === 0 ? done() : fail(new Error(`${args.join(" ")} in ${cwd}:\n${said}`)),
        );
    });

/** Installs (or shares this checkout's packages, when the lock file is the same) and builds. */
async function build(folder) {
    const there = join(folder, "clients");
    const lock = (from) => readFileSync(join(from, "package-lock.json"), "utf8");
    if (existsSync(join(clients, "node_modules")) && lock(clients) === lock(there))
        symlinkSync(join(clients, "node_modules"), join(there, "node_modules"), "junction");
    else await run("npm", ["ci"], there);
    await run("npm", ["run", "build:dashboard"], there);
    await run("npm", ["run", "build:demo"], there);
}

/** Every Date of this process (the made-up answers are stamped here) reads {@link NOW}. */
function stopTheClock() {
    const Real = globalThis.Date;
    globalThis.Date = class extends Real {
        constructor(...args) {
            if (args.length === 0) super(NOW);
            else super(...args);
        }
        static now() {
            return NOW;
        }
    };
}

/** The pages to photograph, from `after`'s own list of screens, plus three it lacks: the
 * front page a stranger sees, the player's view open over This week, and Standings. */
function pagesOf(after, servers, only) {
    const { screensOf, settled, made, json } = after;
    const site = `http://127.0.0.1:${servers.site.address().port}`;
    const extra = [
        { name: "front page", url: `${site}/`, stranger: true },
        {
            name: "player's view",
            url: `${site}/league/`,
            viewport: true,
            before: (page) =>
                page.route("**/api/v1/**/players/**", (route) => json(route, made.playerView())),
            act: async (page) => {
                await page.locator(".otl-job .ot-tap").first().click();
                await page.locator("dialog.otv .otv-bars").waitFor();
                await settled(page);
            },
        },
        {
            name: "Standings",
            url: `${site}/league/`,
            act: async (page) => {
                for (const name of ["More", "Standings"]) {
                    await page.getByRole("button", { name, exact: true }).first().click();
                    await page.mouse.move(0, 0);
                    await settled(page);
                }
            },
        },
    ];
    return [...screensOf(servers.site, servers.demo), ...extra].filter(
        ({ name }) => only === undefined || name.includes(only),
    );
}

/** Fonts, and every picture, the ones further down included: they wait for a scroll. */
const loaded = (page) =>
    page.evaluate(async () => {
        const { document } = globalThis;
        for (const picture of document.images) picture.loading = "eager";
        const all = [...document.images].map((picture) => picture.decode().catch(() => null));
        const late = new Promise((done) => setTimeout(done, 5_000));
        await Promise.race([Promise.all([document.fonts.ready, ...all]), late]);
    });

/** One picture of one page of one version. */
async function photograph(browser, after, screen, settings) {
    const context = await after.phone(browser, {
        ...settings,
        locale: "en-US",
        timezoneId: "America/Chicago",
        deviceScaleFactor: 1,
    });
    try {
        await context.clock.setFixedTime(NOW);
        await context.route(/^https:\/\//, (route) =>
            route.request().resourceType() === "image"
                ? route.fulfill({ contentType: "image/svg+xml", body: SQUARE })
                : route.fallback(),
        );
        if (screen.stranger) await context.addInitScript(() => globalThis.localStorage.clear());
        const page = await context.newPage();
        page.setDefaultTimeout(PAGE_MS);
        await screen.before?.(page);
        await page.goto(screen.url);
        await after.settled(page);
        await screen.act?.(page);
        await loaded(page);
        await page.mouse.move(0, 0);
        return await page.screenshot({
            fullPage: !screen.viewport,
            animations: "disabled",
            caret: "hide",
        });
    } finally {
        await context.close();
    }
}

/** The two pictures compared on a canvas in an empty page; the mask comes back as a PNG. */
async function compare(page, before, after) {
    return page.evaluate(
        async ({ pictures, limit, count }) => {
            const { document, ImageData, Image } = globalThis;
            const read = async (data) => {
                const image = new Image();
                image.src = `data:image/png;base64,${data}`;
                await image.decode();
                const canvas = document.createElement("canvas");
                [canvas.width, canvas.height] = [image.width, image.height];
                const draw = canvas.getContext("2d");
                draw.drawImage(image, 0, 0);
                return draw.getImageData(0, 0, image.width, image.height);
            };
            const differences = (0, eval)(`(${count})`);
            const found = differences(await read(pictures[0]), await read(pictures[1]), limit);
            const { changed, total, width, height, mask } = found;
            if (changed === 0) return { changed, total };
            const canvas = document.createElement("canvas");
            [canvas.width, canvas.height] = [width, height];
            canvas.getContext("2d").putImageData(new ImageData(mask, width, height), 0, 0);
            return { changed, total, mask: canvas.toDataURL("image/png").split(",")[1] };
        },
        {
            pictures: [before.toString("base64"), after.toString("base64")],
            limit: LIMIT,
            count: differences.toString(),
        },
    );
}

const slug = ({ name, device, scheme }) =>
    `${name}-${device}-${scheme}`
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-+/, "");

const html = (text) => text.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

function report(out, changed, failed, refs) {
    const figure = (one, kind, label) =>
        `<figure><figcaption>${label}</figcaption><img loading="lazy" src="${slug(one)}-${kind}.png" alt="${label}"></figure>`;
    const rows = changed.map(
        (one) =>
            `<section><h2>${html(line(one))}</h2><div>${figure(one, "before", "Before")}${figure(one, "after", "After")}${figure(one, "diff", "Difference")}</div></section>`,
    );
    const lost = failed.map((text) => `<li>${html(text)}</li>`).join("");
    writeFileSync(
        join(out, "index.html"),
        `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Changed pages</title>
<style>body{font:14px system-ui;margin:16px}div{display:flex;gap:12px;align-items:flex-start}figure{margin:0;flex:1;min-width:0}img{max-width:100%;border:1px solid #999}</style>
<h1>${changed.length} changed: ${html(refs.before)} to ${html(refs.after)}</h1>
${lost === "" ? "" : `<h2>Could not open</h2><ul>${lost}</ul>`}${rows.join("\n")}`,
    );
}

/** Each page on each device and scheme, {@link AT_ONCE} at a time, both versions in turn. */
async function compareAll(browser, sides, pages, out) {
    const jobs = pages.before.flatMap((_, index) =>
        Object.keys(DEVICES).flatMap((device) =>
            SCHEMES.map((scheme) => ({ index, device, scheme })),
        ),
    );
    const results = [];
    const failed = [];
    let next = 0;
    async function lane() {
        const blank = await browser.newPage();
        while (next < jobs.length) {
            const { index, device, scheme } = jobs[next++];
            const one = { name: pages.after[index].name, device, scheme };
            const settings = { ...DEVICES[device], colorScheme: scheme };
            const take = async () => {
                const pictures = [];
                for (const side of ["before", "after"]) {
                    const screen = pages[side][index];
                    try {
                        pictures.push(await photograph(browser, sides.after, screen, settings));
                    } catch (error) {
                        const why = String(error.message).split("\n")[0];
                        failed.push(
                            `${one.name} ${device} ${scheme}: ${side} could not open (${why})`,
                        );
                        return null;
                    }
                }
                return { pictures, found: await compare(blank, ...pictures) };
            };
            // A line of text can land a pixel off by chance, so a difference is taken
            // again and listed only if it is there every time.
            let taken = await take();
            for (let again = 1; again < TAKES && taken?.found.changed > 0; again += 1)
                taken = await take();
            if (taken === null) continue;
            const { pictures, found } = taken;
            results.push({ ...one, changed: found.changed, total: found.total });
            if (found.changed === 0) continue;
            const save = (kind, data) => writeFileSync(join(out, `${slug(one)}-${kind}.png`), data);
            save("before", pictures[0]);
            save("after", pictures[1]);
            save("diff", Buffer.from(found.mask, "base64"));
        }
        await blank.close();
    }
    await Promise.all(Array.from({ length: AT_ONCE }, lane));
    return { results, failed };
}

/** `after`'s test helpers, which say what the pages are and how they are answered. */
async function helpers(folder) {
    const from = (name) => import(pathToFileURL(join(folder, "clients/tests/e2e", name)).href);
    const [screens, made, answers, audit, browser] = await Promise.all(
        [
            "phone-screens.mjs",
            "league-fixture.mjs",
            "league-answers.mjs",
            "audit.mjs",
            "browser.mjs",
        ].map(from),
    );
    return {
        ...screens,
        made,
        json: answers.json,
        serve: audit.serve,
        launch: browser.launchBrowser,
    };
}

async function main() {
    const chosen = options(process.argv.slice(2));
    const started = process.hrtime.bigint();
    const work = mkdtempSync(join(tmpdir(), "compare-looks-"));
    const watchdog = setTimeout(() => {
        console.error("compare-looks: still running after 20 minutes, giving up");
        process.exit(2);
    }, WHOLE_RUN_MS);
    const servers = [];
    let browser;
    try {
        const folders = { before: join(work, "before"), after: join(work, "after") };
        for (const side of ["before", "after"]) checkOut(chosen[side], folders[side]);
        console.log("building both versions");
        await Promise.all([build(folders.before), build(folders.after)]);
        stopTheClock();
        const after = await helpers(folders.after);
        const pages = {};
        for (const side of ["before", "after"]) {
            const dist = join(folders[side], "clients/dist");
            const site = await after.serve(join(dist, "dashboard"));
            const demo = await after.serve(join(dist, "demo"));
            servers.push(site, demo);
            pages[side] = pagesOf(after, { site, demo }, chosen.only);
        }
        if (pages.after.length === 0) throw new Error(`no page is named "${chosen.only}"`);
        rmSync(chosen.out, { recursive: true, force: true });
        mkdirSync(chosen.out, { recursive: true });
        browser = await after.launch();
        console.log(`photographing ${pages.after.length} pages, four ways each, twice`);
        const { results, failed } = await compareAll(browser, { after }, pages, chosen.out);
        const changed = changedFirst(results);
        report(chosen.out, changed, failed, chosen);
        for (const one of changed) console.log(line(one));
        for (const text of failed) console.log(text);
        const minutes = (Number(process.hrtime.bigint() - started) / 6e10).toFixed(1);
        console.log(
            `${changed.length} of ${results.length} pictures changed, ${failed.length} could not open, ${minutes} min: ${join(chosen.out, "index.html")}`,
        );
    } finally {
        clearTimeout(watchdog);
        await browser?.close();
        for (const server of servers) server.close();
        rmSync(work, { recursive: true, force: true });
    }
}

await main();
