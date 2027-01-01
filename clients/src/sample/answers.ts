/** The sample league's stand-in for the server: the same addresses, answered from files in
 * the page. Nothing is sent anywhere. Each group's answers are loaded when first asked. */
export const NOT_IN_SAMPLE = "Not in the sample";

type Answer = (query: URLSearchParams) => Promise<unknown>;

const week = () => import("./league/week");
const lineup = () => import("./league/lineup");
const trade = () => import("./league/trade");
const race = () => import("./league/race");
const recap = () => import("./league/recap");
const scores = () => import("./league/scores");
const taps = () => import("./league/taps");
const players = () => import("./player-views");
const newest = () => import("./league/newest");

const ANSWERS: Readonly<Record<string, Answer>> = {
  format: async () => (await week()).format,
  pictures: async () => (await week()).pictures,
  waivers: async () => (await week()).waivers,
  "last-week": async () => (await week()).lastWeek,
  followed: async () => (await week()).followed,
  free: async (query) => {
    const all = (await week()).free;
    const position = query.get("position");
    if (position === null) return all;
    return { ...all, position, players: all.players.filter((p) => p.player.position === position) };
  },
  lineup: async () => (await lineup()).lineup,
  "lineup/matchup": async (query) => {
    const team = query.get("team");
    const own = (await lineup()).matchup;
    if (team === null || team === own.mine.teamId || team === own.theirs.teamId) return own;
    const games = Object.values((await scores()).matchups);
    return games.find((g) => g.mine.teamId === team || g.theirs.teamId === team);
  },
  preview: async () => (await lineup()).preview,
  "waiver-money": async () => (await taps()).waiverMoney,
  drops: async (query) =>
    ((await taps()).drops as Readonly<Record<string, unknown>>)[query.get("add") ?? ""],
  rivalries: async () => (await race()).rivalries,
  players: async (query) => (await players()).playerList(query),
  "trade-league": async () => (await trade()).tradeLeague,
  "trade-offers": async () => (await trade()).tradeOffers,
  // With each week's best lineup, which Week by week reads.
  transactions: async () => ({
    ...(await race()).transactions,
    regret: (await newest()).regret,
  }),
  prizes: async () => (await newest()).prizes,
  power: async () => (await race()).power,
  strengths: async () => (await race()).strengths,
  "playoff-odds": async () => (await race()).odds,
  story: async (query) => {
    const stories = (await recap()).stories as Readonly<Record<string, unknown>>;
    const asked = query.get("week");
    return asked === null ? stories[String(Object.keys(stories).length)] : stories[asked];
  },
  history: async () => (await recap()).history,
};

const reply = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });

/** The one question asked by sending something that the sample can answer. */
const SENT: Readonly<Record<string, Answer>> = {
  "trade-ideas": async () => (await trade()).tradeIdeas,
};

/** Asked for outside the league's own address. */
const ELSEWHERE: Readonly<Record<string, Answer>> = {
  "/api/v1/corrections/league": async () => (await taps()).corrections,
  // Your Sunday: the week's games, and the lists of leagues it goes over.
  "/api/v1/nfl/games": async () => (await newest()).nflGames,
  "/api/v1/sleeper/users/sundayscaries/leagues": async () => [(await newest()).userLeague],
  "/api/v1/espn/leagues": () => Promise.resolve([]),
  "/api/v1/practice/espn-leagues": () => Promise.resolve([]),
  "/api/v1/practice/last-season": () => Promise.resolve([]),
  // Search has no made-up players to offer, only its pages.
  "/api/v1/nfl/players/names": () => Promise.resolve({ players: [] }),
};

/** The server's own word for an answer it doesn't have. */
function missing(method: string, url: URL): Response {
  const asked = `${method} ${url.pathname}${url.search}`;
  // In the page, noted for the browser check; while developing, loud.
  ((globalThis as { sampleMissed?: string[] }).sampleMissed ??= []).push(asked);
  if (import.meta.env.DEV) throw new Error(`The sample has no answer for ${asked}`);
  return reply(404, { detail: NOT_IN_SAMPLE });
}

/** What answers an address, or nothing: the league's own, one player's page, or one of the
 * few outside them. */
function answerFor(method: string, url: URL): Answer | undefined {
  const name = /^\/api\/v1\/sleeper\/leagues\/[^/]+\/(.+)$/.exec(url.pathname)?.[1];
  if (name === undefined) return method === "GET" ? ELSEWHERE[url.pathname] : undefined;
  if (method === "POST") return SENT[name];
  if (method !== "GET") return undefined;
  const id = /^players\/([^/]+)$/.exec(name)?.[1];
  if (id === undefined) return ANSWERS[name];
  return async () => (await players()).playerView(id);
}

export const sampleFetch = async (
  address: string,
  init?: { method?: string },
): Promise<Response> => {
  const url = new URL(address, "https://sample.invalid");
  const method = init?.method ?? "GET";
  const body = await answerFor(method, url)?.(url.searchParams);
  if (body !== undefined) return reply(200, body);
  // What would change something is refused in the words the pages show (422's `detail`).
  return method === "GET" ? missing(method, url) : reply(422, { detail: NOT_IN_SAMPLE });
};
