/** The check that no update drops what open pages read (scripts/api-kept.mjs, issue #2346). */
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { compare, exceptions, judge, load, type Description } from "../scripts/api-kept.mjs";

const object = (properties: object, more: object = {}) => ({
  type: "object",
  properties,
  ...more,
});
const ref = (name: string) => ({ $ref: `#/components/schemas/${name}` });
const json = (schema: object) => ({ content: { "application/json": { schema } } });
const text = { type: "string" };
const maybe = (schema: object) => ({ anyOf: [schema, { type: "null" }] });
const list = (...values: string[]) => ({ type: "string", enum: values });

/** One address that answers ``LineupOut``, shaped as given. */
function answers(schema: object, path = "/lineup", name = "LineupOut"): Description {
  return {
    paths: { [path]: { get: { responses: { "200": json(ref(name)) } } } },
    components: { schemas: { [name]: schema } },
  };
}

/** One address that takes ``SwapIn``, shaped as given. */
function takes(schema: object, parameters: object[] = []): Description {
  return {
    paths: { "/swap": { post: { parameters, requestBody: json(ref("SwapIn")), responses: {} } } },
    components: { schemas: { SwapIn: schema } },
  };
}

const said = (before: Description, after: Description): string[] =>
  compare(before, after).map((one) => `${one.warning ? "warns " : ""}${one.name}: ${one.said}`);

describe("what an answer may not do", () => {
  const was = answers(object({ byes: { type: "array", items: text }, week: { type: "integer" } }));

  it("says so in one sentence when a field is renamed", () => {
    const now = answers(
      object({ byeWeeks: { type: "array", items: text }, week: { type: "integer" } }),
    );
    expect(judge(compare(was, now), [], "2027-01-01").errors).toEqual([
      "`LineupOut.byes` was in main and is gone. Pages opened before this update read it.",
    ]);
  });

  it.each([
    ["a kind changed", { byes: text, week: { type: "integer" } }, "LineupOut.byes: was array"],
    [
      "a field may now be empty",
      { byes: maybe({ type: "array", items: text }), week: { type: "integer" } },
      "LineupOut.byes: may now be empty",
    ],
    [
      "a list's entries changed",
      { byes: { type: "array", items: { type: "boolean" } }, week: { type: "integer" } },
      "LineupOut.byes[]: was string",
    ],
  ])("fails when %s", (_, fields, start) => {
    expect(said(was, answers(object(fields)))).toEqual([expect.stringContaining(start)]);
  });

  it("fails when an address is gone", () => {
    expect(said(was, { paths: {}, components: { schemas: {} } })).toEqual([
      expect.stringContaining("GET /lineup: was in main and is gone"),
    ]);
  });

  it("warns, and does not fail, about a new word in a fixed list", () => {
    const words = (...values: string[]) => answers(object({ status: list(...values) }));
    const found = compare(words("out", "doubtful"), words("out", "doubtful", "game-time"));
    const { errors, warnings } = judge(found, [], "2027-01-01");
    expect(errors).toEqual([]);
    expect(warnings).toEqual([expect.stringContaining('can now be "game-time"')]);
  });

  it("finds a field gone from one of several shapes", () => {
    const either = (a: object, b: object) => answers(object({ one: { anyOf: [a, b] } }));
    const player = object({ name: text, team: text });
    const defense = object({ team: text, against: text });
    expect(said(either(player, defense), either(player, object({ team: text })))).toEqual([
      expect.stringContaining("against: was in main and is gone"),
    ]);
  });
});

describe("a choice of two lists of words", () => {
  const lists = { anyOf: [list("name", "points"), list("snaps", "targets")] };
  const sort = (schema: object) => takes(object({}), [{ in: "query", name: "sort", schema }]);

  it("finds nothing against itself, and each word that goes", () => {
    expect(said(sort(lists), sort(lists))).toEqual([]);
    const fewer = { anyOf: [list("name", "points"), list("snaps")] };
    expect(said(sort(lists), sort(fewer))).toEqual([
      expect.stringContaining('no longer takes "targets"'),
    ]);
  });
});

describe("what an answer may do", () => {
  const was = answers(
    object({ status: list("out", "in"), note: maybe(text), n: { type: "integer" } }),
  );

  it.each([
    [
      "add a field",
      { status: list("out", "in"), note: maybe(text), n: { type: "integer" }, more: text },
    ],
    ["stop being empty", { status: list("out", "in"), note: text, n: { type: "integer" } }],
    ["drop a word", { status: list("out"), note: maybe(text), n: { type: "integer" } }],
    ["count in fractions", { status: list("out", "in"), note: maybe(text), n: { type: "number" } }],
  ])("may %s", (_, fields) => {
    expect(said(was, answers(object(fields)))).toEqual([]);
  });

  it("may give a model another name", () => {
    expect(
      said(was, answers(was.components.schemas.LineupOut as object, "/lineup", "Renamed")),
    ).toEqual([]);
  });

  it("may change what only the admin pages read", () => {
    const admin = (fields: object) => answers(object(fields), "/api/v1/admin/counts");
    expect(said(admin({ a: text }), admin({ b: text }))).toEqual([]);
  });
});

describe("what a request may not do", () => {
  const was = takes(
    object({ team: text, n: { type: "integer", maximum: 9 } }, { required: ["team"] }),
  );
  const n = { type: "integer", maximum: 9 };

  it.each([
    [
      "a new field that must be sent",
      object({ team: text, n, to: text }, { required: ["team", "to"] }),
      "SwapIn.to: must now be sent",
    ],
    [
      "a tighter limit",
      object({ team: text, n: { type: "integer", maximum: 5 } }),
      "SwapIn.n: has a tighter limit (maximum 5)",
    ],
    [
      "a fixed list where any text did",
      object({ team: list("a"), n }),
      "SwapIn.team: now takes only a fixed list",
    ],
    [
      "a field that is refused now",
      object({ team: text }, { additionalProperties: false }),
      "SwapIn.n: is no longer accepted",
    ],
  ])("fails on %s", (_, schema, start) => {
    expect(said(was, takes(schema))).toEqual([expect.stringContaining(start)]);
  });

  it("fails on a value no longer accepted", () => {
    const words = (...values: string[]) => takes(object({ kind: list(...values) }));
    expect(said(words("a", "b"), words("a"))).toEqual([
      expect.stringContaining('SwapIn.kind: no longer takes "b"'),
    ]);
  });

  it("fails on a query that must now be sent", () => {
    const week = (required: boolean) => [{ in: "query", name: "week", required, schema: text }];
    expect(said(takes(object({}), week(false)), takes(object({}), week(true)))).toEqual([
      expect.stringContaining("POST /swap week: must now be sent"),
    ]);
  });

  it.each([
    [
      "a new field that may be left out",
      object({ team: text, n, to: text }, { required: ["team"] }),
    ],
    ["a looser limit", object({ team: text, n: { type: "integer", maximum: 20 } })],
    ["a field gone that is ignored", object({ team: text })],
    ["a field that may now be empty", object({ team: maybe(text), n })],
  ])("may take %s", (_, schema) => {
    expect(said(was, takes(schema))).toEqual([]);
  });
});

describe("exceptions", () => {
  const found = [{ name: "LineupOut.byes", said: "was in main and is gone.", warning: false }];
  const allow = (name: string, safeFrom: string) => ({
    file: "byes.json",
    name,
    reason: "r",
    safeFrom,
  });
  const errors = (safeFrom: string, name = "LineupOut.byes") =>
    judge(found, [allow(name, safeFrom)], "2027-02-15").errors;

  it("lets the drop through from its day on", () => {
    expect(errors("2027-02-15")).toEqual([]);
    expect(errors("2027-02-16")).toEqual([expect.stringContaining("safe only from 2027-02-16")]);
  });

  it("asks to be removed after 30 days", () => {
    expect(errors("2027-01-16")).toEqual([]);
    expect(errors("2027-01-15")).toEqual(["byes.json has done its work: remove me."]);
  });

  it("does not cover something else", () => {
    expect(errors("2027-02-01", "LineupOut.week")).toHaveLength(1);
  });

  it("needs a name, a reason and a day", () => {
    expect(judge([], [{ file: "x.json", name: "a" }], "2027-02-15").errors).toEqual([
      expect.stringContaining('x.json needs a "name"'),
    ]);
  });
});

describe("reading the description", () => {
  it("takes one file, or a folder of them", () => {
    const folder = mkdtempSync(join(tmpdir(), "kept-"));
    writeFileSync(join(folder, "a.json"), JSON.stringify(answers(object({ a: text }), "/a", "A")));
    writeFileSync(join(folder, "b.json"), JSON.stringify(answers(object({ b: text }), "/b", "B")));
    expect(Object.keys(load(folder).paths)).toEqual(["/a", "/b"]);
    expect(Object.keys(load(join(folder, "b.json")).paths)).toEqual(["/b"]);
  });

  it("finds nothing against itself, and every exception in place is whole", () => {
    const now = load("api/openapi.json");
    expect(compare(now, now)).toEqual([]);
    const today = new Date().toISOString().slice(0, 10);
    expect(judge([], exceptions("api/dropped"), today).errors).toEqual([]);
  });
});
