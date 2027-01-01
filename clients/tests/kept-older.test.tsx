/** Lineup and Waivers open on the answer the browser kept (league/kept.ts), which an older
 * version of the server may have sent (issue #2347): each is drawn with each field gone in
 * turn, and must show the page or its waiting state, never break. */
import { act, cleanup, render } from "@testing-library/preact";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import type { JSX } from "preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { saveChoice, seenMark } from "../src/league/choice";
import { answerId } from "../src/league/kept";
import { keepAnswer, LAST_ANSWER_KEY } from "../src/league/last-answer";
import { Lineup } from "../src/league/Lineup";
import type { LeagueFetch } from "../src/league/load";
import { keepLines, linesNow } from "../src/league/more-facts";
import { waiversPage } from "../src/league/Waivers";
import { soonLine } from "../src/league/season-soon";
import { StandingsApp } from "../src/nflstandings/StandingsApp";
import { ScheduleApp } from "../src/schedule/ScheduleApp";
import { forgetAccountProbe } from "../src/site/account-probe";
import answers from "./fixtures/kept-answers.json";

const NOW = Date.parse("2026-11-22T19:40:00Z");
const KEY = "key-0123456789abcdef";
const LEAGUE = "1180208371531350016";
type Json = Record<string, unknown>;

/** A device with the access key and a Sleeper league saved on it. */
function memory() {
  const saved = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token: KEY })]]);
  const storage = {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => void saved.set(key, value),
    removeItem: (key: string) => void saved.delete(key),
  };
  saveChoice(storage, { leagueId: LEAGUE, username: "me" });
  return storage;
}

/** Puts ``body`` where the app keeps a ``what`` answer, as yesterday's page did. */
function keptBefore(storage: ReturnType<typeof memory>, what: string, body: unknown): void {
  // A page's own answer (site/use-kept.tsx) is no league's.
  const id = what.startsWith("page-")
    ? { what, platform: "sleeper", league: "", username: null, who: seenMark(KEY) }
    : answerId(
        { storage, token: KEY, platform: "sleeper", leagueId: LEAGUE, username: "me" },
        what,
      );
  if (id === null) throw new Error("not kept");
  keepAnswer(storage, id, body, NOW - 60_000);
}

const never: LeagueFetch = () => new Promise(() => undefined);
const props = (storage: ReturnType<typeof memory>) => ({
  serverUrl: "https://a.example",
  fetch: never,
  token: KEY,
  platform: "sleeper" as const,
  storage,
  now: () => Date.now(),
});

const pageProps = (storage: ReturnType<typeof memory>) => ({
  serverUrl: "https://a.example",
  fetch: never,
  storage,
  hash: { read: () => "", watch: () => () => undefined },
});

/** Every kind of answer that is kept, with its page and a made-up answer. ``null``: it is
 * not a server's answer, and has its own check below. */
const KINDS: Record<
  string,
  { page: (storage: ReturnType<typeof memory>) => JSX.Element; answer: Json } | null
> = {
  lineup: {
    page: (storage) => <Lineup {...props(storage)} leagueId={LEAGUE} username="me" />,
    answer: answers.lineup,
  },
  waivers: {
    page: (storage) => waiversPage({ ...props(storage), onKey: () => undefined }),
    answer: answers.waivers,
  },
  "page-standings": {
    page: (storage) => <StandingsApp {...pageProps(storage)} />,
    answer: answers.standings,
  },
  "page-schedule": {
    page: (storage) => <ScheduleApp {...pageProps(storage)} />,
    answer: answers.schedule as unknown as Json,
  },
  more: null,
  "season-dates": null,
};

beforeEach(() => vi.useFakeTimers({ now: NOW, toFake: ["setTimeout", "clearTimeout", "Date"] }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  forgetAccountProbe();
});

/** ``answer`` with one field gone: each of its own, and each of the first entry of a list. */
function without(answer: Json): [string, Json][] {
  const out: [string, Json][] = Object.keys(answer).map((key) => {
    const copy = structuredClone(answer);
    delete copy[key];
    return [key, copy];
  });
  const lists = (value: unknown, path: (string | number)[]): void => {
    if (Array.isArray(value)) {
      const first: unknown = value[0];
      if (typeof first !== "object" || first === null) return;
      for (const key of Object.keys(first)) {
        const copy = structuredClone(answer);
        const holder = [...path, 0].reduce<unknown>((at, step) => (at as Json)[step], copy);
        delete (holder as Json)[key];
        out.push([`${path.join(".")}[].${key}`, copy]);
      }
      lists(first, [...path, 0]);
    } else if (typeof value === "object" && value !== null) {
      for (const [key, inner] of Object.entries(value)) lists(inner, [...path, key]);
    }
  };
  lists(answer, []);
  return out;
}

/** Draws the page on a kept ``body``; says what went wrong, or ``null``. */
async function draw(what: string, body: unknown): Promise<string | null> {
  const kind = KINDS[what];
  if (!kind) throw new Error(what);
  const storage = memory();
  keptBefore(storage, what, body);
  try {
    const view = render(kind.page(storage));
    await act(async () => void (await vi.advanceTimersByTimeAsync(1)));
    return view.container.textContent === "" ? "drew nothing" : null;
  } catch (error) {
    return String(error);
  } finally {
    cleanup();
  }
}

describe.each([
  ["lineup", "Made up"],
  ["waivers", "Made up"],
  ["page-standings", "Chiefs"],
  ["page-schedule", "Broncos"],
])("a kept %s answer from an older version", (what, shows) => {
  const whole = KINDS[what]?.answer ?? {};

  it("is drawn whole", async () => {
    const storage = memory();
    keptBefore(storage, what, whole);
    const view = render(KINDS[what]!.page(storage));
    await act(async () => void (await vi.advanceTimersByTimeAsync(1)));
    expect(view.container.textContent).toContain(shows);
  });

  it("is drawn, or waited for, with any one field gone", async () => {
    const broken: string[] = [];
    for (const [field, body] of without(whole)) {
      const wrong = await draw(what, body);
      if (wrong !== null) broken.push(`${field}: ${wrong}`);
    }
    expect(broken).toEqual([]);
  });
});

/** What the server sent when each answer was new, shaped as its description then (git
 * history of api/openapi.json): waivers of 15 December, the lineup of 22 December 2026. The
 * repository began on 11 December, so there is nothing three weeks old to take. */
it.each([
  ["lineup", answers.lineupThen],
  ["waivers", answers.waiversThen],
])("opens on a %s answer kept by the first version that kept one", async (what, then) => {
  expect(await draw(what, then)).toBeNull();
});

it("leaves out a kept headline that lacks its line or its time", () => {
  const storage = memory();
  const whose = { storage, token: KEY, platform: "sleeper" as const, username: "me" };
  const league = { ...whose, leagueId: LEAGUE };
  keepLines(league, { luck: "2 wins unlucky", power: "You're 2nd", regret: "4 pts left" }, NOW);
  const record = JSON.parse(storage.getItem(LAST_ANSWER_KEY) ?? "[]") as {
    body: Record<string, Json>;
  }[];
  delete record[0]!.body["luck"]!["line"];
  delete record[0]!.body["power"]!["at"];
  storage.setItem(LAST_ANSWER_KEY, JSON.stringify(record));
  expect(linesNow(league, NOW)).toEqual({ regret: "4 pts left" });
});

it("words the kept season dates with any one field of a date gone", () => {
  const row = {
    key: "deadline",
    label: "Trade deadline",
    at: null,
    firstWeek: null,
    lastWeek: 11,
    weekEnds: "2026-11-23T20:15:00-05:00",
    note: null,
  };
  for (const field of Object.keys(row)) {
    const older: Json = { ...row };
    delete older[field];
    expect(() =>
      soonLine([older as unknown as Parameters<typeof soonLine>[0][number]], NOW),
    ).not.toThrow();
  }
});

/** The kinds a source file keeps: what it names to ``keepId`` where it calls ``keepAnswer``.
 * A file that keeps under a name this can't read is listed by its own name. */
function keptKinds(file: string, source: string): string[] {
  // The pages' hook keeps under what each of its pages names.
  if (file.endsWith("use-kept.tsx")) return [];
  const pages = [...source.matchAll(/useKept\(\{\s+storage,\s+token,\s+what: "([^"]+)"/g)];
  if (pages.length > 0) return pages.map(([, what]) => `page-${what}`);
  if (!/(?<!function )\bkeepAnswer\(/.test(source)) return [];
  const constant = (name: string): string | undefined =>
    new RegExp(`const ${name} = "([^"]+)"`).exec(source)?.[1];
  const named = [...source.matchAll(/keepId\([^,()]+, (?:"([^"]+)"|(\w+))\)/g)].map(
    ([, text, name]) => text ?? constant(name ?? "") ?? file,
  );
  return named.length > 0 ? named : [file];
}

const sources = (folder: string): string[] =>
  readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });

describe("the list of what is kept", () => {
  it("has every kind the code keeps", () => {
    const inCode = sources("src").flatMap((file) => keptKinds(file, readFileSync(file, "utf8")));
    expect([...new Set(inCode)].sort()).toEqual(Object.keys(KINDS).sort());
  });

  it("would name a new one", () => {
    const made = 'const id = keepId(whose, "standings");\nkeepAnswer(storage, id, body, now);';
    expect(keptKinds("a.ts", made)).toEqual(["standings"]);
    expect(keptKinds("b.ts", "keepAnswer(storage, someId, body, now);")).toEqual(["b.ts"]);
  });
});
