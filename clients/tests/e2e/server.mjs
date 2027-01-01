// A stand-in for the backend, for the browser tests: a few lines of Node on
// 127.0.0.1 that answer /healthz, optionally serve a folder of static files (as the
// backend will serve the dashboard), and speak just enough websocket to take a hello
// and send back what the backend's channel really sent (the recorded messages), and
// keep what a client says after its hello (pick hints).
import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join } from "node:path";

import { themeInitHash } from "../../scripts/theme-init-plugin.mjs";

/** One websocket text frame, server to client (never masked). */
function frame(text) {
    const data = Buffer.from(text);
    let head;
    if (data.length < 126) {
        head = Buffer.from([0x81, data.length]);
    } else if (data.length < 65536) {
        head = Buffer.alloc(4);
        head[0] = 0x81;
        head[1] = 126;
        head.writeUInt16BE(data.length, 2);
    } else {
        head = Buffer.alloc(10);
        head[0] = 0x81;
        head[1] = 127;
        head.writeBigUInt64BE(BigInt(data.length), 2);
    }
    return Buffer.concat([head, data]);
}

/** Client frames (masked, short, as a hello and a hint always are) from the front
 * of `buffer`: their text and opcodes, and what is left over for the next read. */
function clientFrames(buffer) {
    const frames = [];
    while (buffer.length >= 2) {
        let length = buffer[1] & 127;
        let at = 2;
        if (length === 126) {
            if (buffer.length < 4) break;
            length = buffer.readUInt16BE(2);
            at = 4;
        } else if (length === 127) {
            throw new Error("a client frame was longer than expected");
        }
        if (buffer.length < at + 4 + length) break;
        const mask = buffer.subarray(at, at + 4);
        const body = buffer.subarray(at + 4, at + 4 + length);
        frames.push({
            opcode: buffer[0] & 15,
            text: Buffer.from(body.map((byte, i) => byte ^ mask[i % 4])).toString("utf8"),
        });
        buffer = buffer.subarray(at + 4 + length);
    }
    return { frames, rest: buffer };
}

const TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".mp4": "video/mp4",
    ".woff2": "font/woff2",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
};

const DASHBOARD_CSP =
    `default-src 'none'; script-src 'self' '${themeInitHash()}'; connect-src 'self'; img-src 'self' data: https://a.espncdn.com https://g.espncdn.com https://sleepercdn.com; media-src 'self'; ` +
    "style-src 'unsafe-inline'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; " +
    "manifest-src 'self'; worker-src 'self'";

/** The draft page's alone (`askSleeper`): it reads a followed draft from Sleeper. */
const DRAFT_PAGE_CSP = DASHBOARD_CSP.replace(
    "connect-src 'self'",
    "connect-src 'self' https://api.sleeper.app",
);

/** Every file under `folder`, by the path it is served at. Read once, up front, so
 * a request can only ever name one of them. */
function filesIn(folder, prefix = "/") {
    const found = new Map();
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
        const path = join(folder, entry.name);
        if (entry.isDirectory()) {
            for (const [name, file] of filesIn(path, `${prefix}${entry.name}/`))
                found.set(name, file);
        } else {
            found.set(`${prefix}${entry.name}`, {
                body: readFileSync(path),
                type: TYPES[extname(entry.name)] ?? "application/octet-stream",
            });
        }
    }
    return found;
}

/**
 * @param {unknown[]} recorded the messages every hello is answered with
 * @param {{ askSleeper?: boolean, staticDir?: string, stats?: { body: unknown, token: string }, strategies?: { body: unknown, token: string }, mine?: { body: unknown, token: string }, access?: { token: string, account: string }, refuseChannel?: boolean, me?: Record<string, unknown> }} [options]
 *   `stats`: answer `GET /api/v1/stats` with `body` to a caller with `token`, 401 else
 *   `strategies`: the same for `GET /api/v1/strategies`
 *   `access`: answer `GET /api/v1/access` (the settings page's key check) as the
 *   backend does (api/access.py): `account` to a caller with `token`, 401 else
 *   `mine`: the same as `stats` for `GET /api/v1/espn/feeds/mine`
 *   `me`: what `GET /auth/me` answers (a server without Google sign-in by default)
 *   `askSleeper`: the draft page gets the backend's policy for it, which allows Sleeper's
 *   API (the test must answer those requests itself); without it the browser refuses them
 *   `refuseChannel`: drop every websocket as soon as it opens (a broken server)
 * @returns the server (not yet listening), the hellos it has been sent, what
 *   clients said after their hello, the Sleeper feeds posted to it, `push(messages)` (one or
 *   a list) to every open channel, and `dropChannels()`, which loses the connection for good
 */
export function standInServer(recorded, options = {}) {
    const files = options.staticDir ? filesIn(options.staticDir) : new Map();
    const hellos = [];
    const said = [];
    const feeds = [];
    const channels = new Set();
    let cut = false;
    const server = createServer((request, response) => {
        const path = new URL(request.url ?? "/", "http://stand-in").pathname;
        const name = path === "/" ? "/index.html" : path;
        const file = files.get(name);
        const draftPage =
            options.askSleeper === true && ["/index.html", "/host/index.html"].includes(name);
        if (file !== undefined) {
            // The backend's CSP for the dashboard (api/web.py), so a page that breaks it
            // fails here as it would on the server.
            response.writeHead(200, {
                "content-type": file.type,
                "cache-control": "no-store",
                "content-security-policy": draftPage ? DRAFT_PAGE_CSP : DASHBOARD_CSP,
            });
            response.end(file.body);
            return;
        }
        if (path === "/auth/me") {
            // A server without Google sign-in, as the backend says it (api/auth.py).
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify(options.me ?? { signedIn: false, google: false }));
            return;
        }
        if (path === "/api/v1/account/draft-reading") {
            // The "Get ready" line on the Draft page (issue #1358): no draft room read yet.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ espn: null, sleeper: null }));
            return;
        }
        if (path === "/api/v1/board/notes") {
            // The person's prep-board notes (api/board.py): one tag, for the panel's badge.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify(options.notes ?? []));
            return;
        }
        if (path === "/api/v1/board/notes/order") {
            // The order they put their list in: none.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ players: [] }));
            return;
        }
        if (path === "/api/v1/board/since") {
            // "Since you last looked" (issue #2708): the season runs, so no card.
            response.writeHead(200, { "content-type": "application/json" });
            const since = { since: "2027-09-01", off: true, hasList: false, players: [] };
            response.end(JSON.stringify(since));
            return;
        }
        if (path === "/api/v1/nfl/byes") {
            // Read as a draft opens (api/nfl_byes.py): none are known here.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ season: null, byes: {} }));
            return;
        }
        if (path === "/api/v1/headlines") {
            // The News button on the pick card (issue #3267): nothing written about anybody.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ headlines: [], lastRead: null, next: null }));
            return;
        }
        if (path.startsWith("/api/v1/plans/")) {
            // The person's draft plan (api/plan.py), read as a draft opens: they have none.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ rounds: [] }));
            return;
        }
        if (path.startsWith("/api/v1/mate-notes/")) {
            // The person's notes on leaguemates (api/mates.py): they have none.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify({ notes: [], questions: [] }));
            return;
        }
        if (path === "/api/v1/rewind") {
            // The seasons ready to replay (api/rewind.py): one, so the menu keeps its link.
            response.writeHead(200, { "content-type": "application/json" });
            response.end(JSON.stringify(["2025"]));
            return;
        }
        if (path === "/api/v1/espn/leagues" || path === "/api/v1/practice/espn-leagues") {
            // The Draft page asks for both (#2377): this account has no ESPN league.
            response.writeHead(200, { "content-type": "application/json" });
            response.end("[]");
            return;
        }
        const showcase =
            path === "/api/v1/stats"
                ? options.stats
                : path === "/api/v1/strategies"
                  ? options.strategies
                  : path === "/api/v1/espn/feeds/mine"
                    ? options.mine
                    : undefined;
        if (showcase !== undefined) {
            const ok = request.headers.authorization === `Bearer ${showcase.token}`;
            response.writeHead(ok ? 200 : 401, { "content-type": "application/json" });
            response.end(JSON.stringify(ok ? showcase.body : { detail: "no key" }));
            return;
        }
        if (path === "/api/v1/access" && options.access !== undefined) {
            const ok = request.headers.authorization === `Bearer ${options.access.token}`;
            response.writeHead(ok ? 200 : 401, { "content-type": "application/json" });
            const body = ok ? { account: options.access.account, version: "0" } : { detail: "no" };
            response.end(JSON.stringify(body));
            return;
        }
        if (request.method === "POST" && /^\/api\/v1\/sleeper\/drafts\/\d+\/feed$/.test(path)) {
            let body = "";
            request.on("data", (chunk) => (body += chunk));
            request.on("end", () => {
                feeds.push({ path, authorization: request.headers.authorization, body });
                response.writeHead(200, { "content-type": "application/json" });
                response.end(JSON.stringify({ taken: true }));
            });
            return;
        }
        response.writeHead(path === "/healthz" ? 200 : 404, {
            "content-type": "application/json",
        });
        response.end("{}");
    });
    server.on("upgrade", (request, socket) => {
        if (options.refuseChannel || cut) {
            socket.destroy();
            return;
        }
        channels.add(socket);
        socket.on("close", () => channels.delete(socket));
        const accept = createHash("sha1")
            .update(`${request.headers["sec-websocket-key"]}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`)
            .digest("base64");
        socket.write(
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
                `Sec-WebSocket-Accept: ${accept}\r\n\r\n`,
        );
        socket.on("error", () => undefined);
        let pending = Buffer.alloc(0);
        let greeted = false;
        socket.on("data", (buffer) => {
            const { frames, rest } = clientFrames(Buffer.concat([pending, buffer]));
            pending = rest;
            for (const { opcode, text } of frames) {
                if (opcode !== 1) continue; // close, ping: nothing to keep
                if (!greeted) {
                    greeted = true;
                    hellos.push({ path: request.url, hello: JSON.parse(text) });
                    for (const message of recorded) socket.write(frame(JSON.stringify(message)));
                } else {
                    said.push(text);
                }
            }
        });
    });
    /** Cut every open channel and refuse new ones: the connection is lost. */
    const dropChannels = () => {
        cut = true;
        for (const socket of channels) socket.destroy();
    };
    /** Send more of what the backend says to every open channel. */
    const push = (messages) => {
        for (const socket of channels) {
            for (const message of [messages].flat()) socket.write(frame(JSON.stringify(message)));
        }
    };
    return { server, hellos, said, feeds, dropChannels, push };
}
