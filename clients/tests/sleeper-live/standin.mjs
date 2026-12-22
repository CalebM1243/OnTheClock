/* global structuredClone */
// A stand-in Sleeper for rehearsing the nightly Sleeper mock draft test without Sleeper:
// the draft page (an empty page that opens the draft's socket, as Sleeper's does), the
// page's socket (Phoenix frames, as recorded from Sleeper in December 2026), and
// Sleeper's public API, playing a real recorded draft
// (backend/tests/sleeper_live/bundle.py writes it). The real extension, the real server
// and the test's own checks run against it unchanged.
//
// The API is answered in two places from the same draft: to the browser (the
// extension's worker and content script) through the browser's routes, and to our
// server over HTTP on 127.0.0.1. Each counts its own reads, so the test can tell the
// extension's feed from the server reading Sleeper itself.
//
// What breaks it on purpose (OTC_SLEEPER_BREAK), to show the test fails loudly:
// - "api": Sleeper's API renames each pick's `player_id` to `playerId`, as if Sleeper
//   changed its API: neither the extension's feed nor the server can read a pick.
// - "socket": the page's socket names neither the draft nor its picks (a new topic and
//   event names), as if Sleeper changed its draft page: the extension's page tap hears
//   nothing it knows, so no pick hint and no player on the block reach the panel.
import { createServer } from "node:http";

const API = "https://api.sleeper.app/v1/";
const GATEWAY = /^wss:\/\/gateway\.sleeper\.com\//;

/** The draft page: Sleeper's is a large app; all the extension needs of it is the
 * address (the draft's id) and the socket it opens. */
const page = (draftId) => `<!doctype html><html><head><meta charset="utf-8">
<title>Stand-in Sleeper draft room</title>
<style>body{font:13px system-ui;margin:0;padding:12px;background:#18202f;color:#dde}</style>
</head><body><h1>Stand-in Sleeper draft ${draftId}</h1><ol id="board"></ol>
<script>
window.__socket = new WebSocket("wss://gateway.sleeper.com/socket/websocket?vsn=2.0.0");
window.__socket.addEventListener("open", () =>
  window.__socket.send(JSON.stringify(["3", "3", "draft:${draftId}", "phx_join", {}])));
</script></body></html>`;

/** Show a pick on the stand-in page (for the screenshots; nothing reads it). */
function showPick(line) {
    const item = document.createElement("li");
    item.textContent = line;
    document.querySelector("#board").append(item);
}

const pickName = (pick) => `${pick.metadata.first_name} ${pick.metadata.last_name}`.trim();

/**
 * The stand-in for one recorded draft (`spec`: the bundle's `snake` or `auction`).
 * Returns its address for the server, `install(context)` for the browser, and `play`.
 */
export async function standInSleeper(spec, { breakage = "", log = () => {} } = {}) {
    const draft = structuredClone(spec.draft);
    const draftId = String(draft.draft_id);
    const teams = Number(draft.settings.teams);
    const auction = draft.type === "auction";
    const shown = [];
    /** Reads of the picks and of the draft: by the browser (the extension) and by
     * our server, and any path the stand-in doesn't know. */
    const reads = { browser: { picks: 0, draft: 0 }, server: { picks: 0, draft: 0 }, unknown: [] };
    const published = new Map(); // pick number -> ms when Sleeper "made" it
    const nominations = []; // {pickNo, playerId, name, at}
    const sockets = [];
    const announced = { picks: 0, blocks: 0 };

    const pickOut = (pick) => {
        if (breakage !== "api") return pick;
        const { player_id: playerId, ...rest } = pick;
        return { ...rest, playerId };
    };
    /** Sleeper's answer for an API path (without /v1), or undefined if unknown. */
    function answer(path) {
        const bare = path.split("?")[0].replace(/\/+$/, "");
        if (bare === `/draft/${draftId}/picks`) return { kind: "picks", body: shown.map(pickOut) };
        if (bare === `/draft/${draftId}`) return { kind: "draft", body: draft };
        if (bare === `/draft/${draftId}/traded_picks`) return { kind: "other", body: [] };
        if (bare === "/state/nfl")
            return {
                kind: "other",
                body: { season: "2026", season_type: "off", week: 0, league_season: "2027" },
            };
        if (bare === "/players/nfl") return { kind: "other", body: {} };
        return undefined;
    }

    const server = createServer((request, response) => {
        const url = new URL(request.url, "http://stand-in");
        let status = 200;
        let body;
        const projection = /^\/projections\/nfl\/(\d{4})$/.exec(url.pathname);
        if (projection !== null) {
            body = spec.projections[projection[1]] ?? [];
        } else if (url.pathname.startsWith("/v1/")) {
            const found = answer(url.pathname.slice(3));
            if (found === undefined) {
                reads.unknown.push(url.pathname);
                status = 404;
                body = null;
            } else {
                if (found.kind !== "other") reads.server[found.kind] += 1;
                body = found.body;
            }
        } else {
            status = 404;
            body = null;
        }
        const text = JSON.stringify(body);
        response.writeHead(status, {
            "content-type": "application/json",
            "content-length": Buffer.byteLength(text),
        });
        response.end(text);
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const base = `http://127.0.0.1:${server.address().port}`;

    function send(event, payload) {
        let frame = [null, null, `draft:${draftId}`, event, payload];
        if (breakage === "socket") {
            // A changed page: the room has a new topic and events, and its payloads
            // no longer carry the draft's id or say "pick".
            const plain = JSON.parse(
                JSON.stringify(payload).replaceAll(draftId, "room").replace(/pick/gi, "sel"),
            );
            frame = [
                null,
                null,
                "room:lobby",
                event.replace(/draft_updated|player_picked/, "room_state"),
                plain,
            ];
        }
        const text = JSON.stringify(frame);
        for (const socket of sockets) socket.send(text);
    }

    async function install(context) {
        // Nothing leaves the machine: Sleeper's other addresses and OnTheClock's own
        // server (the extension's default before it is set up) get no answer. Routes
        // added later win, so the stand-in's own come after these.
        await context.route(/^https:\/\/([a-z0-9-]+\.)*sleeper\.(com|app)\//, (route) =>
            route.abort(),
        );
        await context.route(/^https:\/\/ontheclock-production\.up\.railway\.app\//, (route) =>
            route.abort(),
        );
        await context.route("https://sleeper.com/draft/nfl/**", (route) =>
            route.fulfill({ contentType: "text/html", body: page(draftId) }),
        );
        await context.route(`${API}**`, (route) => {
            const request = route.request();
            const headers = { "access-control-allow-origin": "*" };
            if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
            const found = answer(new URL(request.url()).pathname.slice(3));
            if (found === undefined) reads.unknown.push(new URL(request.url()).pathname);
            else if (found.kind !== "other") reads.browser[found.kind] += 1;
            return route.fulfill({
                status: found === undefined ? 404 : 200,
                headers,
                contentType: "application/json",
                body: JSON.stringify(found?.body ?? null),
            });
        });
        await context.routeWebSocket(GATEWAY, (socket) => {
            sockets.push(socket);
            socket.onMessage((message) => {
                // Phoenix: answer a join or a heartbeat with an "ok".
                try {
                    const [joinRef, ref, topic, event] = JSON.parse(String(message));
                    if (event === "phx_join" || event === "heartbeat")
                        socket.send(
                            JSON.stringify([
                                joinRef,
                                ref,
                                topic,
                                "phx_reply",
                                { status: "ok", response: {} },
                            ]),
                        );
                } catch {
                    // not a frame
                }
            });
        });
    }

    function makePick(pagePlay, pick) {
        shown.push(pick);
        published.set(Number(pick.pick_no), Date.now());
        draft.last_picked = Date.now();
        announced.picks += 1;
        send("player_picked", pick);
        send("draft_updated_by_pick", draft);
        const price = auction ? ` $${pick.metadata.amount}` : "";
        return pagePlay
            .evaluate(
                showPick,
                `${pick.pick_no}. ${pickName(pick)}${price} (team ${pick.draft_slot})`,
            )
            .catch(() => {});
    }

    /** Whose turn it is to put a player up after `sold` sales: in turn, skipping
     * full teams (as Sleeper does). */
    function nominatorAfter(sold) {
        const rounds = Number(draft.settings.rounds);
        const bought = new Map();
        for (const pick of shown)
            bought.set(pick.draft_slot, (bought.get(pick.draft_slot) ?? 0) + 1);
        for (let step = 0; step < teams; step += 1) {
            const slot = ((sold + step) % teams) + 1;
            if ((bought.get(slot) ?? 0) < rounds) return slot;
        }
        return 1;
    }

    /**
     * Play the draft, `limit` picks at most. `ourTurn(pickNo)` is awaited before each
     * of our picks in a snake (and before each of our nominations in an auction): the
     * test checks the panel then. `gapMs` is the time between the computer's picks.
     */
    async function play(pagePlay, { limit, ourTurn, gapMs, lotMs }) {
        for (let i = 0; i < 100 && sockets.length === 0; i += 1) await pagePlay.waitForTimeout(100);
        if (sockets.length === 0) throw new Error("stand-in: the page never opened its socket");
        draft.status = "drafting";
        draft.start_time = Date.now();
        send("draft_updated", draft);
        const picks = spec.picks.slice(0, limit);
        for (const pick of picks) {
            const no = Number(pick.pick_no);
            if (!auction) {
                const slot = no % teams === 0 ? teams : no % teams;
                const round = Math.ceil(no / teams);
                const column = round % 2 === 1 ? slot : teams + 1 - slot;
                if (Number(pick.draft_slot) !== column)
                    throw new Error(`stand-in: pick ${no} is not team ${pick.draft_slot}'s turn`);
                if (column === spec.mySlot) await ourTurn(no);
                else await pagePlay.waitForTimeout(gapMs);
                await makePick(pagePlay, pick);
                continue;
            }
            const nominator = nominatorAfter(no - 1);
            draft.metadata.nominating_slot = String(nominator);
            send("draft_updated", draft);
            if (nominator === spec.mySlot) await ourTurn(no);
            const at = Date.now();
            Object.assign(draft.metadata, {
                nominated_player_id: pick.player_id,
                highest_offer: "1",
                offering_slot: String(nominator),
                timer_end_at: new Date(at + 30_000).toISOString(),
                last_action_at: String(at),
            });
            nominations.push({ pickNo: no, playerId: pick.player_id, name: pickName(pick), at });
            announced.blocks += 1;
            send("draft_updated_by_nomination", draft);
            await pagePlay.waitForTimeout(lotMs / 2);
            const amount = Number(pick.metadata.amount);
            if (amount > 1 || Number(pick.draft_slot) !== nominator) {
                const now = Date.now();
                send("new_draft_offer", {
                    amount,
                    player_id: pick.player_id,
                    slot: Number(pick.draft_slot),
                    pick_no: no,
                    time: now,
                    user_id: pick.picked_by,
                    draft_id: draftId,
                });
                Object.assign(draft.metadata, {
                    highest_offer: String(amount),
                    offering_slot: String(pick.draft_slot),
                    last_action_at: String(now),
                });
                send("draft_updated_by_offer", draft);
            }
            await pagePlay.waitForTimeout(lotMs / 2);
            for (const key of [
                "nominated_player_id",
                "highest_offer",
                "offering_slot",
                "timer_end_at",
            ])
                delete draft.metadata[key];
            draft.metadata.last_action_at = String(Date.now());
            await makePick(pagePlay, pick);
        }
        if (picks.length === spec.picks.length) {
            draft.status = "complete";
            send("draft_updated", draft);
        }
        log(`stand-in: played ${picks.length} picks`);
    }

    return {
        draftId,
        auction,
        base,
        url: `https://sleeper.com/draft/nfl/${draftId}`,
        install,
        play,
        reads,
        published,
        nominations,
        announced,
        truth: () =>
            shown.map((pick) => ({
                pickNo: Number(pick.pick_no),
                name: pickName(pick),
                position: pick.metadata.position,
                slot: Number(pick.draft_slot),
                amount: auction ? Number(pick.metadata.amount) : null,
            })),
        close: () => new Promise((resolve) => server.close(() => resolve())),
    };
}
