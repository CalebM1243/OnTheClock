/* global window */
// A stand-in ESPN for rehearsing the nightly test without ESPN or an account: the
// draft room page (the parts of ESPN's layout espn-page.mjs reads), ESPN's read API
// (league and players) and the room's socket, playing a real recorded mock draft
// (backend/tests/espn_live/bundle.py writes it). The real extension, the real server
// and the test's own checks run against it unchanged.
//
// What breaks it on purpose (OTC_ESPN_BREAK), to show the test fails loudly:
// - "selected": the socket renames its pick line (SELECTED -> PICKED), as if ESPN
//   changed its protocol: the extension hears nothing it knows, our board stays empty.
// - "css": the page renames the class holding players' last names, as if ESPN
//   restyled its board: the test can no longer read ESPN's picks.

export const STANDIN_URL = (bundle) =>
    `https://fantasy.espn.com/football/draft?leagueId=${bundle.leagueId}&seasonId=${bundle.season}&teamId=${bundle.myTeam}&memberId=%7BSTAND-IN%7D`;

const PAGE = `<!doctype html><html><head><meta charset="utf-8"><title>Stand-in ESPN draft room</title>
<style>body{font:13px system-ui;margin:0;padding:8px;background:#f6f7f9}
.draftBoardGrid{display:grid;gap:2px}.draft-board-grid-pick-cell{background:#fff;min-height:28px;font-size:10px}
.completedPick{background:#dfe}</style></head><body>
<div class="clock__container">STAND-IN</div>
<div class="current-pick-module-container"><div class="contents"><div class="on-the-clock"></div></div></div>
<div class="pickArea"></div>
<div class="roster__dropdown"><select></select></div>
<div class="draftBoardGrid__container"><div class="draft-board-grid-header"></div><div class="draftBoardGrid"></div></div>
<script>
window.__clicked = 0;
window.__socket = new WebSocket("wss://fantasydraft.espn.com/game-1/league-1/JOIN?1=1");
</script></body></html>`;

/** Fill the stand-in page's board for `teams` x `rounds` (in the page). */
function layout({ headers, rounds, mine, lastName }) {
    const head = document.querySelector(".draft-board-grid-header");
    const grid = document.querySelector(".draftBoardGrid");
    grid.style.gridTemplateColumns = `repeat(${headers.length}, 80px)`;
    grid.style.gridAutoFlow = "column";
    grid.style.gridTemplateRows = `repeat(${rounds}, auto)`;
    for (const name of headers) {
        const cell = document.createElement("div");
        cell.className = "draft-board-grid-header-cell";
        cell.textContent = name;
        head.append(cell);
        const option = document.createElement("option");
        option.textContent = name;
        option.selected = name === headers[mine - 1];
        document.querySelector(".roster__dropdown select").append(option);
    }
    const teams = headers.length;
    for (let column = 0; column < teams; column += 1) {
        for (let round = 1; round <= rounds; round += 1) {
            const cell = document.createElement("div");
            cell.className = "draft-board-grid-pick-cell upcomingPick";
            const inRound = round % 2 === 1 ? column + 1 : teams - column;
            cell.dataset.no = String((round - 1) * teams + inRound);
            const top = document.createElement("div");
            top.className = "roundPick";
            top.textContent = `${round}.${inRound}`;
            const first = document.createElement("span");
            first.className = "playerFirstName";
            const last = document.createElement("span");
            last.className = lastName;
            const pill = document.createElement("span");
            pill.className = "positionPill";
            cell.append(top, first, last, pill);
            grid.append(cell);
        }
    }
}

/** Show pick `no` made, and who is on the clock next (in the page). */
function showPick({ no, name, position, next, nextMine, lastName }) {
    const cell = document.querySelector(`.draft-board-grid-pick-cell[data-no="${no}"]`);
    if (cell !== null) {
        const space = name.indexOf(" ");
        cell.querySelector(".playerFirstName").textContent =
            space < 0 ? name : name.slice(0, space);
        cell.querySelector(`.${lastName}`).textContent = space < 0 ? "" : name.slice(space + 1);
        cell.querySelector(".positionPill").textContent = position;
        cell.classList.replace("upcomingPick", "completedPick");
    }
    const box = document.querySelector(".current-pick-module-container .contents");
    box.classList.toggle("own-pick", nextMine);
    box.querySelector(".on-the-clock").textContent =
        next === null ? "" : `On the Clock: Pick ${next}`;
    const area = document.querySelector(".pickArea");
    area.replaceChildren();
    if (nextMine) {
        const button = document.createElement("button");
        button.className = "Button Button--alt ttu Button--draft";
        button.textContent = "DRAFT";
        button.onclick = () => {
            window.__clicked += 1;
        };
        area.append(button);
    }
}

/**
 * Set the stand-in up in `context`; returns `play(page, limit)`, which plays the
 * recorded picks (at most `limit`) once the extension is listening.
 */
export async function installStandIn(context, bundle, { breakage = "", log = () => {} } = {}) {
    const lastName = breakage === "css" ? "playerSurname" : "playerLastName";
    const origin = "https://fantasy.espn.com";
    const cors = {
        "access-control-allow-origin": origin,
        "access-control-allow-credentials": "true",
        "access-control-allow-headers": "x-fantasy-filter, x-fantasy-platform, x-fantasy-source",
        "access-control-allow-methods": "GET, OPTIONS",
    };
    // Nothing leaves the machine in a rehearsal: ESPN's other addresses and
    // OnTheClock's own server (the extension's default before it is set up) get no
    // answer. Routes added later win, so the stand-in's own come after these.
    await context.route(/^https:\/\/([a-z0-9-]+\.)*espn\.com\//, (route) => route.abort());
    await context.route(/^https:\/\/ontheclock-production\.up\.railway\.app\//, (route) =>
        route.abort(),
    );
    await context.route("https://fantasy.espn.com/football/draft**", (route) =>
        route.fulfill({ contentType: "text/html", body: PAGE }),
    );
    await context.route("https://lm-api-reads.fantasy.espn.com/**", (route) => {
        const request = route.request();
        if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
        const url = new URL(request.url());
        let body = null;
        if (
            url.pathname.endsWith(`/seasons/${bundle.season}/segments/0/leagues/${bundle.leagueId}`)
        ) {
            body = bundle.league;
        } else if (url.pathname.endsWith(`/seasons/${bundle.season}/players`)) {
            body = bundle.players;
        }
        return route.fulfill({
            status: body === null ? 404 : 200,
            headers: cors,
            contentType: "application/json",
            body: JSON.stringify(body ?? { message: "not in the stand-in" }),
        });
    });
    const sockets = [];
    await context.routeWebSocket(/fantasydraft\.espn\.com/, (socket) => {
        sockets.push(socket);
        socket.onMessage(() => {});
        socket.send(bundle.init);
    });
    const say = (line) => {
        const sent = breakage === "selected" ? line.replace(/^SELECTED /, "PICKED ") : line;
        for (const socket of sockets) socket.send(sent);
    };
    const headers = Array.from({ length: bundle.teams }, (_, i) =>
        i + 1 === bundle.myTeam ? "Our Stand-in Team" : `Team ${i + 1}`,
    );
    const snakeTeam = (no) => {
        const round = Math.floor((no - 1) / bundle.teams) + 1;
        const index = (no - 1) % bundle.teams;
        return round % 2 === 1 ? index + 1 : bundle.teams - index;
    };

    /** Play the draft; our turns wait for the test's DRAFT press (or 25 s). */
    async function play(page, limit = bundle.picks.length, { cpuMs = 250 } = {}) {
        await page.evaluate(layout, {
            headers,
            rounds: bundle.rounds,
            mine: bundle.myTeam,
            lastName,
        });
        for (let i = 0; i < 100 && sockets.length === 0; i += 1) await page.waitForTimeout(100);
        if (sockets.length === 0) throw new Error("stand-in: the page never opened its socket");
        await page.evaluate(showPick, {
            no: 0,
            name: "",
            position: "",
            next: 1,
            nextMine: snakeTeam(1) === bundle.myTeam,
            lastName,
        });
        say(`SELECTING ${snakeTeam(1)} 30000`);
        const picks = bundle.picks.slice(0, limit);
        for (const [index, pick] of picks.entries()) {
            const no = index + 1;
            if (pick.team !== snakeTeam(no))
                throw new Error(`stand-in: pick ${no} is not team ${pick.team}'s turn`);
            if (pick.team === bundle.myTeam) {
                const before = await page.evaluate(() => window.__clicked);
                for (let w = 0; w < 250; w += 1) {
                    if ((await page.evaluate(() => window.__clicked)) > before) break;
                    await page.waitForTimeout(100);
                }
            } else {
                await page.waitForTimeout(cpuMs);
            }
            const next = no < picks.length ? no + 1 : null;
            say(`SELECTED ${pick.team} ${pick.playerId} 1`);
            if (next !== null) say(`SELECTING ${snakeTeam(next)} 30000`);
            await page.evaluate(showPick, {
                no,
                name: pick.name,
                position: pick.position,
                next,
                nextMine: next !== null && snakeTeam(next) === bundle.myTeam,
                lastName,
            });
        }
        log(`stand-in: played ${picks.length} picks`);
    }
    return { play, url: STANDIN_URL(bundle), total: bundle.teams * bundle.rounds };
}
