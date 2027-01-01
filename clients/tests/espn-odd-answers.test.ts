/**
 * The extension's ESPN reader on thousands of odd copies of a real league's answers (#2428;
 * docs/REAL-LEAGUE-TEST.md). A place is a path with every number in it read as one, so the
 * hundreds of numbers of a stat line are one place. Each place is changed once for the middle
 * entry and once for all of them. Nothing may throw, and a fault in one part may not stop the
 * others. `ODD=all` tries every kind of change.
 */
import { createHash } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { webDigest } from "../src/core/espn";
import { readShare } from "../src/extension/espn-share";
import { bundle, readFrom, readLeague, type Captured } from "./espn-real-league";

type Path = readonly string[];
const LEFT_OUT = Symbol("left out");
const EVERY_KIND: Readonly<Record<string, unknown>> = {
  "left out": LEFT_OUT,
  empty: null,
  "a text": "odd",
  "minus one": -1,
  huge: 1e15,
  half: 1.5,
  "a group": { odd: 1 },
};
const KINDS = Object.entries(EVERY_KIND).slice(0, process.env.ODD === "all" ? undefined : 3);
const COPIES = join(tmpdir(), "espn-odd-answers");

const ALL_PARTS = ["waivers", "transactions", "rivalries", "scouting", "practice", "share"];
const LEAGUE_PARTS = ["waivers", "transactions", "rivalries", "scouting"];

/** Places whose change rightly stops parts: the places, the parts, and why. */
const STOPS: readonly (readonly [RegExp, readonly string[], string])[] = [
  [/^\.teams(\.\*(\.id|\.owners(\.\*)?)?)?$/, ALL_PARTS, "no teams, or yours can't be told"],
  [/^\.scoringPeriodId$/, LEAGUE_PARTS, "with no week there is nothing to read up to"],
  [/^\.settings(\.rosterSettings(\.lineupSlotCounts(\.\*)?)?)?$/, ["transactions"], "no lineup"],
  [
    /^\.teams\.\*\.roster(\.entries(\.\*(\.lineupSlotId|\.playerId)?)?)?$/,
    ["transactions"],
    "who started is what the history is",
  ],
  [/^\.draftDetail(\.drafted)?$/, ["share"], "only a finished draft is shared"],
  [/^\.draftDetail\.picks(\.\*(\.playerId)?)?$/, ["share"], "a draft with no players in it"],
  [/^\.teams\.\*\.primaryOwner$/, ["scouting", "share"], "every team given one owner is nobody's"],
];

const mayStop = (place: string, part: string): boolean =>
  STOPS.some(([places, stopped]) => places.test(place) && stopped.includes(part));

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;
const nameOf = (holder: object, key: string): string =>
  Array.isArray(holder) || /^-?\d+$/.test(key) ? "*" : key;

/** Every place under `value`, named. */
function placesIn(value: unknown, at = "", found = new Set<string>()): Set<string> {
  if (!isObject(value)) return found;
  for (const [key, inside] of Object.entries(value)) {
    const place = `${at}.${nameOf(value, key)}`;
    found.add(place);
    placesIn(inside, place, found);
  }
  return found;
}

/** The answers cut down to what a read needs: the first of each list, two of a
 * numbered group, and any later one with a place not seen yet. Teams are all kept. */
function cutDown(requests: readonly Captured[]): Captured[] {
  const seen = new Set<string>();
  const cut = (value: unknown, at: string, name: string): unknown => {
    if (!isObject(value)) return value;
    const list = Array.isArray(value);
    const entries = Object.entries(value);
    const numbered = list || entries.every(([key]) => /^-?\d+$/.test(key));
    const few = name === "teams" ? Infinity : list ? 1 : 2;
    const kept: [string, unknown][] = [];
    for (const [i, [key, inside]] of entries.entries()) {
      const place = `${at}.${nameOf(value, key)}`;
      const fresh = (): boolean =>
        !seen.has(place) || [...placesIn(inside, place)].some((one) => !seen.has(one));
      if (numbered && i >= few && !fresh()) continue;
      seen.add(place);
      kept.push([key, cut(inside, place, key)]);
    }
    return Object.freeze(list ? kept.map(([, inside]) => inside) : Object.fromEntries(kept));
  };
  return requests.map((request) => ({ ...request, body: cut(request.body, "", "") }));
}

interface Hit {
  readonly request: number;
  readonly path: Path;
}

function hitsByPlace(requests: readonly Captured[]): Map<string, Hit[]> {
  const places = new Map<string, Hit[]>();
  const walk = (value: unknown, at: string, path: Path, request: number): void => {
    if (!isObject(value)) return;
    for (const [key, inside] of Object.entries(value)) {
      const place = `${at}.${nameOf(value, key)}`;
      const hit = { request, path: [...path, key] };
      const hits = places.get(place);
      if (hits === undefined) places.set(place, [hit]);
      else hits.push(hit);
      walk(inside, place, hit.path, request);
    }
  };
  requests.forEach((request, i) => walk(request.body, "", [], i));
  return places;
}

/** A copy of `value` with `change` at each path; what isn't on a path is shared, frozen. */
function changed(value: unknown, paths: readonly Path[], change: unknown): unknown {
  const below = new Map<string, Path[]>();
  for (const [key, ...rest] of paths) {
    const under = below.get(key!);
    if (under === undefined) below.set(key!, [rest]);
    else under.push(rest);
  }
  const entries = Object.entries(value as object).flatMap(([key, inside]): [string, unknown][] => {
    const rest = below.get(key);
    if (rest === undefined) return [[key, inside]];
    if (rest.some((path) => path.length === 0)) return change === LEFT_OUT ? [] : [[key, change]];
    return [[key, changed(inside, rest, change)]];
  });
  return Array.isArray(value) ? entries.map(([, inside]) => inside) : Object.fromEntries(entries);
}

const withChange = (requests: readonly Captured[], hits: readonly Hit[], change: unknown) =>
  requests.map((request, i) => {
    const paths = hits.filter((hit) => hit.request === i).map((hit) => hit.path);
    return paths.length === 0
      ? request
      : { ...request, body: changed(request.body, paths, change) };
  });

/** What a read of these answers gives, by part; the different ones are kept on disk. */
async function parts(requests: readonly Captured[], copies: Set<string>): Promise<string[]> {
  /** Frozen, so handed over as they are: a reader that wrote to one would throw. */
  const asIs = (body: unknown): unknown => body;
  const read = await readLeague(requests, asIs);
  const share = await readShare(
    { leagueId: bundle.leagueId, season: bundle.season },
    bundle.ownerSwid,
    readFrom(requests, asIs),
    webDigest,
  );
  const sent = [
    ...read.sent.map((message) => [message.route ?? "waivers", message.snapshot] as const),
    ...read.practice.map((message) => ["practice", message.snapshot] as const),
    ...("snapshot" in share ? [["share", share.snapshot] as const] : []),
  ];
  for (const [part, snapshot] of sent) {
    const text = JSON.stringify(snapshot);
    const name = `${part}-${createHash("sha1").update(text).digest("hex")}.json`;
    if (!copies.has(name)) writeFileSync(join(COPIES, name), text);
    copies.add(name);
  }
  return sent.map(([part]) => part);
}

describe("the extension on odd answers", () => {
  it("throws nothing, and a fault in one part leaves the others", async () => {
    mkdirSync(COPIES, { recursive: true });
    const small = cutDown(bundle.requests);
    const places = hitsByPlace(small);
    const whole = new Set<string>();
    for (const request of bundle.requests) placesIn(request.body, "", whole);
    expect([...places.keys()].sort()).toEqual([...whole].sort());
    const copies = new Set<string>();
    const all = await parts(small, copies);
    expect(all).toEqual(ALL_PARTS);

    const faults: string[] = [];
    for (const [place, hits] of places) {
      const sets = [[hits[Math.floor(hits.length / 2)]!], ...(hits.length > 1 ? [hits] : [])];
      for (const [kind, change] of KINDS) {
        for (const set of sets) {
          const who = `${place} ${kind}, ${set.length > 1 ? "all" : "one"}`;
          try {
            const got = await parts(withChange(small, set, change), copies);
            const gone = all.filter((part) => !got.includes(part) && !mayStop(place, part));
            if (gone.length > 0) faults.push(`${who}: stops ${gone.join(", ")}`);
          } catch (error) {
            faults.push(`${who}: threw ${String(error)}`);
          }
        }
      }
    }
    expect(faults).toEqual([]);
  }, 120_000);
});
