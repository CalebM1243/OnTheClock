/** The sample league's stand-in for the server: the same addresses, answered from files in
 * the page. Nothing is sent anywhere. Each group's answers are loaded when first asked. */
export const NOT_IN_SAMPLE = "Not in the sample";

type Answer = (query: URLSearchParams) => Promise<unknown>;

const week = () => import("./league/week");
const lineup = () => import("./league/lineup");
const trade = () => import("./league/trade");
const race = () => import("./league/race");
const recap = () => import("./league/recap");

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
  "lineup/matchup": async () => (await lineup()).matchup,
  "trade-league": async () => (await trade()).tradeLeague,
  "trade-offers": async () => (await trade()).tradeOffers,
  transactions: async () => (await race()).transactions,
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

export const sampleFetch = async (
  address: string,
  init?: { method?: string },
): Promise<Response> => {
  const url = new URL(address, "https://sample.invalid");
  const name = /^\/api\/v1\/sleeper\/leagues\/[^/]+\/(.+)$/.exec(url.pathname)?.[1];
  const method = init?.method ?? "GET";
  const from = method === "GET" ? ANSWERS : method === "POST" ? SENT : {};
  const body = await (name === undefined ? undefined : from[name]?.(url.searchParams));
  if (body !== undefined) return reply(200, body);
  // What would change something is refused in the words the pages show (422's `detail`).
  return reply(method === "GET" ? 404 : 422, { detail: NOT_IN_SAMPLE });
};
