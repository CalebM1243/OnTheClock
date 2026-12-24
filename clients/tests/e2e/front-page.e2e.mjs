// The front page a stranger sees at /app/, in a real Chromium on a phone (390 px) and a
// laptop, served by the stand-in server as the backend would serve it: a stranger, an
// invited one, a full server, someone signed in, someone with a key saved, and a link to a
// draft. The last four must see exactly the draft page of before.
//
//   npm run build:dashboard && node tests/e2e/front-page.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes whatever happens.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const WAIT = 15_000;
const SENTENCE = /Live draft help is the specialty/;
/** What the live-draft code is bundled as: it must not reach a stranger. */
const DRAFT_CODE = /LivePanel|boot-app/;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

/** A server with the stand-in's static files and `me` as its answer to /auth/me. */
async function serverWith(me) {
    const { server } = standInServer([], { staticDir: dashboard, me });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    return { server, url: `http://127.0.0.1:${server.address().port}` };
}

/** Whether `locator`'s box is inside the window, down to `limit` px from the top. */
async function within(page, locator, limit) {
    const box = await locator.boundingBox();
    return box !== null && box.y >= 0 && box.y + box.height <= limit;
}

async function noSideways(page) {
    return page.evaluate(
        () => document.scrollingElement.scrollWidth <= document.documentElement.clientWidth,
    );
}

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({
        headless: true,
        ...(executablePath ? { executablePath } : {}),
    });
    const servers = [];
    try {
        const open = async (me, context, path = "/") => {
            const { server, url } = await serverWith(me);
            servers.push(server);
            const page = await context.newPage();
            const problems = [];
            const requests = [];
            const outside = [];
            page.on("pageerror", (error) => problems.push(String(error)));
            page.on("console", (message) => {
                if (message.type() === "error") problems.push(message.text());
            });
            page.on("request", (request) => {
                requests.push(request.url());
                if (!request.url().startsWith(url)) outside.push(request.url());
            });
            await page.goto(`${url}${path}`);
            return { page, problems, requests, outside, url };
        };
        const phone = await browser.newContext({
            viewport: { width: 390, height: 667 },
            deviceScaleFactor: 1,
            isMobile: true,
            hasTouch: true,
        });
        const laptop = await browser.newContext({ viewport: { width: 1280, height: 800 } });
        phone.setDefaultTimeout(WAIT);
        laptop.setDefaultTimeout(WAIT);

        // A stranger on a phone, on the smallest screen we design for (390 x 667).
        const invited = { signedIn: false, google: true, signup: "invite" };
        let run = await open(invited, phone);
        const { page } = run;
        const heading = page.getByRole("heading", { level: 1 });
        await heading.waitFor();
        const button = page.getByRole("link", { name: /Sign in with Google/ }).first();
        await page.getByText("Sign in with Google (invite only)").first().waitFor();
        check(
            (await page.title()) === "Handcuff: Fantasy Football Helper",
            "the page is titled for the front page",
        );
        check(
            (await within(page, page.getByText(SENTENCE), 667)) &&
                (await within(page, button, 667)),
            "at 390 x 667 the sentence and the sign-in button are visible without scrolling",
        );
        const picture = page.getByRole("img", { name: /The Handcuff panel in a draft/ });
        await picture.waitFor();
        const pictureBox = await picture.boundingBox();
        check(
            pictureBox !== null && pictureBox.y < 667 - 80,
            "the picture of the panel starts well inside the first screen",
        );
        await page.setViewportSize({ width: 390, height: 844 });
        check(
            (await within(page, page.getByText(SENTENCE), 844)) &&
                (await within(page, button, 844)) &&
                (await picture.boundingBox()).y + 300 < 844,
            "at 390 x 844 the sentence, the sign-in button and most of the picture show",
        );
        await page.waitForFunction(() => document.querySelector(".otf-picture")?.complete);
        check(
            await page.evaluate(() => document.querySelector(".otf-picture").naturalWidth > 0),
            "the picture loaded",
        );
        check(await noSideways(page), "the front page fits a phone");
        await page.getByText(/needs the Chrome extension on a computer once/).waitFor();
        check(true, "a phone is told ESPN leagues need the extension on a computer once");
        check(
            (await page.getByText("Works with Sleeper and ESPN").count()) === 1 &&
                (await page.getByText(/never picks for you/).count()) === 1 &&
                (await page.getByText("It is free.").count()) === 1 &&
                (await page.getByText(/isn't made by Sleeper, ESPN or the NFL/).count()) === 1,
            "it says it works with Sleeper and ESPN, only reads, is free and is not theirs",
        );
        for (const [name, href] of [
            ["Guide", "guide/"],
            ["Privacy", "privacy/"],
            ["Terms", "terms/"],
            ["Contact", "privacy/#contact"],
        ]) {
            check(
                (await page.getByRole("link", { name, exact: true }).getAttribute("href")) === href,
                `the ${name} link is there`,
            );
        }
        check(
            run.requests.every((url) => !DRAFT_CODE.test(url)),
            "a stranger downloads none of the live-draft code",
        );
        check(
            run.requests.some((url) => url.endsWith("front-panel.jpg")),
            "it fetched the panel picture",
        );
        check(run.outside.length === 0, "nothing outside the server was asked for");
        check(run.problems.length === 0, `no page errors (${run.problems.join("; ")})`);
        check(
            (await page.getByLabel("Access key").isVisible()) === false,
            "the access key box is folded away",
        );
        await page.getByText("I have an access key").tap();
        await page.getByLabel("Access key").waitFor();
        check(await page.getByLabel("Access key").isVisible(), "I have an access key opens it");
        await page.getByLabel("Access key").fill("otc_phone_key_0123456789");
        await page.getByRole("button", { name: "Use this key" }).tap();
        await page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(
            (await page.title()) === "OnTheClock" &&
                (await page.getByLabel("Access key").inputValue()) === "otc_phone_key_0123456789",
            "a key leads to the draft page with the key saved, and its own title",
        );
        await page.reload();
        await page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(true, "with a key saved, the next visit opens the draft page, not the front page");
        await page.context().close();

        // The words follow the server's sign-up setting.
        const phone2 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone2.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: true, signup: "open" }, phone2);
        await run.page
            .getByRole("link", { name: "Sign in with Google", exact: true })
            .first()
            .waitFor();
        await run.page.getByText("Free. No invite needed.").first().waitFor();
        check(true, "open sign-up: the button and a free, no-invite line");
        check(
            (await run.page
                .getByRole("link", { name: "Sign in with Google", exact: true })
                .first()
                .getAttribute("href")) === "/auth/google/start?next=%2Fapp%2F",
            "the button starts Google sign-in and comes back to the app",
        );
        await phone2.close();
        const phone3 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone3.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: true, signup: "full" }, phone3);
        await run.page
            .getByText(/Sign in with Google \(full for new people\)/)
            .first()
            .waitFor();
        await run.page
            .getByText(/full for new people right now/)
            .first()
            .waitFor();
        check(true, "full: the button and the line say it is full for new people");
        await phone3.close();
        const phone4 = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        phone4.setDefaultTimeout(WAIT);
        run = await open({ signedIn: false, google: false }, phone4);
        await run.page.getByLabel("Access key").waitFor();
        check(
            (await run.page.getByRole("link", { name: /Sign in with Google/ }).count()) === 0,
            "a server without Google sign-in shows the key box open and no Google button",
        );
        await phone4.close();

        // A laptop: the sentence, the picture and the sign-in button are all in the window.
        run = await open(invited, laptop);
        await run.page.getByRole("heading", { level: 1 }).waitFor();
        await run.page.waitForFunction(() => document.querySelector(".otf-picture")?.complete);
        check(
            (await within(run.page, run.page.getByText(SENTENCE), 800)) &&
                (await within(
                    run.page,
                    run.page.getByRole("link", { name: /Sign in/ }).first(),
                    800,
                )) &&
                (await within(
                    run.page,
                    run.page.getByRole("img", { name: /The Handcuff panel/ }),
                    800,
                )),
            "on a laptop the sentence, the picture and the sign-in button are visible",
        );
        check(await noSideways(run.page), "the front page fits a laptop");
        check(
            (await run.page.getByText(/needs the Chrome extension on a computer once/).count()) ===
                0,
            "a laptop is not given the phone note",
        );
        await run.page.context().clearCookies();

        // Signed in: exactly the draft page of today, with no front page flash left behind.
        const signedIn = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        signedIn.setDefaultTimeout(WAIT);
        run = await open(
            { signedIn: true, google: true, email: "a@b.test", signup: "open" },
            signedIn,
        );
        await run.page.getByRole("button", { name: "Follow the draft" }).waitFor();
        await run.page.getByText("Signed in as").waitFor();
        check(
            (await run.page.title()) === "OnTheClock" &&
                (await run.page
                    .getByRole("heading", { level: 1, name: /help you win your league/ })
                    .count()) === 0,
            "signed in: the draft page, its own title, and the front page is gone",
        );
        await run.page.reload();
        await run.page.getByRole("button", { name: "Follow the draft" }).waitFor();
        check(
            (await run.page.getByRole("heading", { name: /help you win your league/ }).count()) ===
                0,
            "signed in, the next visit goes straight to the draft page",
        );
        await signedIn.close();

        // A link to a draft: the draft page, not the front page.
        const linked = await browser.newContext({
            viewport: { width: 390, height: 844 },
            isMobile: true,
            hasTouch: true,
        });
        linked.setDefaultTimeout(WAIT);
        run = await open(invited, linked, "/?draft=123456789");
        await run.page
            .getByText(/Connecting|Waiting|Opening|draft/i)
            .first()
            .waitFor();
        check(
            (await run.page.getByRole("heading", { name: /help you win your league/ }).count()) ===
                0 && (await run.page.title()) === "OnTheClock",
            "a link to a draft opens the draft page",
        );
        check(
            run.requests.some((url) => DRAFT_CODE.test(url)),
            "the draft page does load the live-draft code",
        );
        await linked.close();
        await laptop.close();
    } finally {
        await browser.close();
        for (const server of servers) server.close();
    }
}

try {
    await main();
    console.log("front page e2e: all passed");
} finally {
    clearTimeout(watchdog);
}
