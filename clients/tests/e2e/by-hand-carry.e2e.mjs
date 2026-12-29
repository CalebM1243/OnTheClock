// The live feed dies mid-draft: after 20 seconds behind, the phone page offers "Go on by
// hand"; one tap opens the Practice page in a new tab with the board the server already
// has (77 picks), and the next pick is entered by typing a name and pressing Enter. No
// earlier pick is typed. In a real Chromium against stand-in routes.
//
//   npm run build:dashboard && node tests/e2e/by-hand-carry.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the whole run is stopped
// after two minutes.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { PHONE, WAIT, check, serve } from "./audit.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const TOKEN = "e2e-token-0123456789";
const SLEEPER = "1180000000000000990";
const PRACTICE = `practice-${"cd".repeat(16)}`;
const TEAMS = 10;
const ROUNDS = 15;
const ME = 2;
const CARRIED = 77;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

const EVERYONE = Array.from({ length: 200 }, (_, i) => ({
    playerId: String(5000 + i),
    name: `Player ${String(i + 1).padStart(3, "0")}`,
    position: ["QB", "RB", "WR", "TE"][i % 4],
    nflTeam: "KC",
    adp: i + 1,
}));

function slotAt(pickNo) {
    const round = Math.ceil(pickNo / TEAMS);
    const within = ((pickNo - 1) % TEAMS) + 1;
    return round % 2 === 1 ? within : TEAMS + 1 - within;
}

/** The practice routes, with the board of a followed draft behind "from-draft". */
function practiceRoutes() {
    const server = { picks: [], asked: [], picked: [], typed: 0 };
    const state = () => {
        const pickNo = server.picks.length + 1;
        const slot = slotAt(pickNo);
        return {
            draftId: PRACTICE,
            slot: ME,
            managerId: `m${ME}`,
            teams: TEAMS,
            rounds: ROUNDS,
            picksMade: server.picks.length,
            totalPicks: TEAMS * ROUNDS,
            complete: false,
            yourTurn: slot === ME,
            clock: {
                pickNo,
                round: Math.ceil(pickNo / TEAMS),
                roundPick: ((pickNo - 1) % TEAMS) + 1,
                slot,
                managerId: `m${slot}`,
            },
            clockTeam: slot === ME ? "You" : `Team ${slot}`,
            recent: [],
            mine: [],
            leaguemates: [],
            notes: [],
            auction: null,
            byHand: true,
            entered: [...server.picks],
            canUndo: true,
        };
    };
    const answer = async (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        const body = request.postData() ? JSON.parse(request.postData()) : {};
        if (path.endsWith("/from-draft")) {
            server.asked.push(body);
            server.picks = EVERYONE.slice(0, CARRIED).map((p) => p.playerId);
            return json(route, state(), 201);
        }
        if (path.endsWith("/players")) {
            const q = (new URL(request.url()).searchParams.get("q") ?? "").toLowerCase();
            const taken = new Set(server.picks);
            const found = EVERYONE.filter(
                (p) => !taken.has(p.playerId) && p.name.toLowerCase().includes(q),
            );
            return json(route, { players: found.slice(0, 60) });
        }
        if (path.endsWith("/pick")) {
            server.picked.push(body);
            server.picks.push(body.playerId);
            return json(route, state());
        }
        return json(route, state());
    };
    return { server, answer };
}

/** The live channel of the followed draft: the recorded board, every moment of it behind
 * (the platform feed has gone quiet). */
function behindChannel(ws) {
    ws.onMessage(() => {
        for (const message of recorded) {
            const behind =
                message.type === "live"
                    ? {
                          ...message,
                          snapshot: {
                              ...message.snapshot,
                              stale: true,
                              context: { ...message.snapshot.context, draftId: SLEEPER },
                          },
                      }
                    : message;
            ws.send(JSON.stringify(behind));
        }
    });
}

async function main() {
    check(existsSync(join(dashboard, "index.html")), "the dashboard has been built");
    const server = await serve(dashboard);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const context = await browser.newContext(PHONE);
        context.setDefaultTimeout(WAIT);
        const practice = practiceRoutes();
        await context.route("**/api/v1/practice/**", practice.answer);
        await context.route("**/api/v1/practice", practice.answer);
        await context.route("**/auth/me", (route) =>
            json(route, { google: false, signedIn: false }),
        );
        await context.route("**/api/v1/board/notes", (route) => json(route, []));
        await context.routeWebSocket(/\/channel$/, (ws) => {
            if (ws.url().includes(`/sleeper/drafts/${SLEEPER}/`)) behindChannel(ws);
        });
        // Where the key leads: a page this check has no answers for.
        await context.route("**/league/", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<meta name=viewport content=width=device-width><title>League</title><style>@view-transition { navigation: auto }</style>",
            }),
        );
        const page = await context.newPage();
        // The 20 seconds behind are passed on the page's own clock, not waited out.
        await page.clock.install();
        const errors = [];
        page.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
        await page.goto(`${base}/`);
        // A stranger opens on the front page: give it the key, which opens League.
        // The front page opens the key box by itself once the server says it has no Google sign-in.
        await page.getByRole("heading", { level: 1 }).waitFor();
        await page.waitForLoadState("networkidle");
        if (!(await page.getByLabel("Access key").isVisible())) {
            await page.getByText("I have an access key").tap();
        }
        await page.getByLabel("Access key").fill(TOKEN);
        await page.getByRole("button", { name: "Use this key" }).tap();
        await page.waitForURL(/\/league\//);
        await page.goto(`${base}/`);
        await page.getByLabel("Draft link or number").fill(SLEEPER);
        await page.getByRole("button", { name: "Follow the draft" }).tap();
        await page.getByText("Which team is yours?").waitFor();
        await page
            .locator(".otc-picker button")
            .nth(ME - 1)
            .tap();
        await page.getByText(/may be a few picks behind/).waitFor();
        const offer = page.getByRole("button", { name: "Go on by hand" });
        await page.clock.runFor(10_000);
        check((await offer.count()) === 0, "no button yet, 10 seconds into being behind");
        await page.clock.runFor(12_000);
        await offer.waitFor();
        check(true, "after 20 seconds behind the phone page offers Go on by hand");
        const [carried] = await Promise.all([context.waitForEvent("page"), offer.tap()]);
        carried.setDefaultTimeout(WAIT);
        carried.on("pageerror", (error) => errors.push(`page error: ${error.message}`));
        await carried.getByRole("region", { name: "Enter the picks" }).waitFor();
        check(
            practice.server.asked.length === 1 &&
                practice.server.asked[0].slot === ME &&
                practice.server.asked[0].draftId === SLEEPER,
            "the new tab asked the server to carry the followed draft over, once",
        );
        check(
            (await carried.getByTestId("pick-line").innerText()).includes(
                `pick ${CARRIED + 1} of ${TEAMS * ROUNDS}`,
            ),
            `the board starts at pick ${CARRIED + 1}, with the earlier ${CARRIED} picks in`,
        );
        check(!new URL(carried.url()).search.includes("from="), "the ask leaves the address");
        check(
            (await page.getByTestId("by-hand-offer").count()) === 1,
            "the live draft is still running in the first tab",
        );
        check(
            (await page.getByTestId("by-hand-offer").innerText()).includes(
                "holds the picks you enter",
            ),
            "the first tab's notice says where the picks are",
        );
        check(
            (await page.getByRole("button", { name: "Open another copy" }).count()) === 1,
            "the button now offers another copy",
        );
        // The next pick, by typing and Enter. No earlier pick is typed.
        await carried.keyboard.type("Player 100");
        await carried.getByText(/Enter takes Player 100/).waitFor();
        await carried.keyboard.press("Enter");
        await carried.waitForFunction(
            (next) => document.body.innerText.includes(`pick ${next} of`),
            CARRIED + 2,
        );
        check(
            practice.server.picked.length === 1 && practice.server.picked[0].pickNo === CARRIED + 1,
            "the next pick was entered, and it was the only one",
        );
        check(errors.length === 0, `no page errors: ${errors.join("; ")}`);
    } finally {
        await browser.close();
        server.close();
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error.message);
        process.exit(1);
    });
