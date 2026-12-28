// Fails when the server's description drops or changes something an already open page, or an
// installed extension, relies on (issue #2346). Shapes are compared, not model names.
//
//   node scripts/api-kept.mjs <main's api folder or file> <this branch's> [<exceptions folder>]
import { readdirSync, readFileSync, statSync } from "node:fs";
import { basename, join } from "node:path";
import { pathToFileURL } from "node:url";

// The rule for what may change freely: only the owner's own pages read these.
const FREE = (path) => path.includes("/admin");
const DAYS_AN_EXCEPTION_LASTS = 30;
const DAY = 86_400_000;
const UPPER = ["maximum", "exclusiveMaximum", "maxLength", "maxItems"];
const LOWER = ["minimum", "exclusiveMinimum", "minLength", "minItems"];
const METHODS = ["get", "put", "post", "delete", "patch"];
const READ = "Pages opened before this update read it.";
const SENT = "Pages opened before this update still send what they did.";

/** The description in one file, or in every .json file of a folder, as one. */
export function load(path) {
    const files = statSync(path).isDirectory()
        ? readdirSync(path)
              .filter((name) => name.endsWith(".json"))
              .map((name) => join(path, name))
        : [path];
    const whole = { paths: {}, components: { schemas: {} } };
    for (const file of files) {
        const part = JSON.parse(readFileSync(file, "utf8"));
        Object.assign(whole.paths, part.paths);
        Object.assign(whole.components.schemas, part.components?.schemas ?? part.schemas);
    }
    return whole;
}

/** A schema with its references followed and "or null" taken out of its choices. */
function shape(doc, schema = {}) {
    let ref = null;
    let at = schema;
    while (at.$ref) {
        ref = at.$ref.split("/").at(-1);
        at = doc.components.schemas[ref] ?? {};
    }
    const choices = at.anyOf ?? at.oneOf;
    if (!choices) return { ref, empty: at.type === "null", options: [{ ref, at }] };
    const parts = choices.map((choice) => shape(doc, choice));
    const full = parts.filter((part) => part.options[0].at.type !== "null");
    return {
        ref: ref ?? (full.length === 1 ? full[0].ref : null),
        empty: parts.some((part) => part.empty),
        options: full.flatMap((part) => part.options),
    };
}

const kindOf = (at) => {
    if (at.type) return at.type === "integer" ? "number" : at.type;
    if (at.properties) return "object";
    return at.enum || "const" in at ? "string" : "anything";
};

const words = (at) => at.enum ?? ("const" in at ? [at.const] : null);

/** The old choice that a new one stands for: of its kind, sharing the most fields, or of
 * two lists of words, the most words. */
function twin(option, others) {
    const mine = option.at.properties ?? {};
    const said = words(option.at) ?? [];
    const likeness = (other) => {
        const theirs = Object.keys(other.at.properties ?? {});
        const shared = theirs.filter((key) => key in mine).length;
        const named = other.ref !== null && other.ref === option.ref;
        const same = (words(other.at) ?? []).filter((word) => said.includes(word)).length;
        return (named ? 1000 : 0) + shared + same - (theirs.length - shared) / 1000;
    };
    return others
        .filter((other) => kindOf(other.at) === kindOf(option.at))
        .sort((a, b) => likeness(b) - likeness(a))[0];
}

class Comparison {
    constructor(before, after) {
        this.before = before;
        this.after = after;
        this.seen = new Set();
        this.found = new Map();
    }

    report(name, said, warning = false) {
        if (!this.found.has(`${name} ${said}`))
            this.found.set(`${name} ${said}`, { name, said, warning });
    }

    /** Compare what was (``old``) with what is (``now``), for an answer or a request. */
    schema(old, now, name, asked) {
        const was = shape(this.before, old);
        const is = shape(this.after, now);
        const key = JSON.stringify([old, now, asked]);
        if (this.seen.has(key)) return;
        this.seen.add(key);
        const label = was.ref && !name.includes(".") ? was.ref : name;
        if (!asked && is.empty && !was.empty)
            this.report(name, `may now be empty, and never was. ${READ}`);
        if (asked && was.empty && !is.empty) this.report(name, `may no longer be empty. ${SENT}`);
        this.kinds(was, is, label, asked);
        // Each old choice is held against the one that stands for it now.
        for (const a of was.options) {
            const b = twin(a, is.options);
            if (b) this.option(a, b, was.options.length === 1 ? label : (a.ref ?? label), asked);
        }
    }

    kinds(was, is, name, asked) {
        const olds = new Set(was.options.map((option) => kindOf(option.at)));
        const news = new Set(is.options.map((option) => kindOf(option.at)));
        const [from, into] = asked ? [olds, news] : [news, olds];
        const lost = [...from].filter((kind) => !into.has(kind) && !into.has("anything"));
        if (lost.length === 0 || olds.size === 0) return;
        const change = `was ${[...olds].join(" or ")} and is now ${[...news].join(" or ")}`;
        this.report(name, `${change}. ${asked ? SENT : READ}`);
    }

    option(a, b, name, asked) {
        this.words(a.at, b.at, name, asked);
        if (asked) this.limits(a.at, b.at, name);
        this.fields(a.at, b.at, name, asked);
        if (a.at.items && b.at.items) this.schema(a.at.items, b.at.items, `${name}[]`, asked);
        const [one, two] = [a.at.additionalProperties, b.at.additionalProperties];
        if (typeof one === "object" && typeof two === "object")
            this.schema(one, two, `${name}{}`, asked);
    }

    words(a, b, name, asked) {
        const [was, is] = [words(a), words(b)];
        if (asked) {
            if (is && !was) this.report(name, `now takes only a fixed list of words. ${SENT}`);
            const gone = (was ?? []).filter((word) => is && !is.includes(word));
            for (const word of gone) this.report(name, `no longer takes "${word}". ${SENT}`);
            return;
        }
        if (!was) return;
        if (!is && kindOf(b) === "string")
            this.report(name, "was one of a fixed list of words and is now any text.", true);
        for (const word of (is ?? []).filter((one) => !was.includes(one)))
            this.report(name, `can now be "${word}", which pages opened before don't know.`, true);
    }

    limits(a, b, name) {
        const tighter = [
            ...UPPER.filter((key) => key in b && !(b[key] >= a[key])),
            ...LOWER.filter(
                (key) => key in b && !(b[key] <= (a[key] ?? (key === "minLength" ? 0 : NaN))),
            ),
        ];
        if ("pattern" in b && a.pattern !== b.pattern) tighter.push("pattern");
        for (const key of tighter)
            this.report(name, `has a tighter limit (${key} ${b[key]}). ${SENT}`);
    }

    fields(a, b, name, asked) {
        const now = b.properties ?? {};
        for (const [key, old] of Object.entries(a.properties ?? {})) {
            if (key in now) this.schema(old, now[key], `${name}.${key}`, asked);
            else if (!asked) this.report(`${name}.${key}`, `was in main and is gone. ${READ}`);
            else if (b.additionalProperties === false)
                this.report(`${name}.${key}`, `is no longer accepted. ${SENT}`);
        }
        if (!asked) return;
        const needed = (b.required ?? []).filter((key) => !(a.required ?? []).includes(key));
        for (const key of needed) this.report(`${name}.${key}`, `must now be sent. ${SENT}`);
    }

    parameters(old, now, where) {
        const key = (p) => `${p.in} ${p.name}`;
        const olds = new Map((old.parameters ?? []).map((p) => [key(p), p]));
        for (const p of now.parameters ?? []) {
            const was = olds.get(key(p));
            const name = `${where} ${p.name}`;
            if (p.required && !was?.required) this.report(name, `must now be sent. ${SENT}`);
            if (was) this.schema(was.schema, p.schema, name, true);
        }
    }

    operation(old, now, where) {
        this.parameters(old, now, where);
        const body = (op) => op.requestBody?.content?.["application/json"]?.schema;
        if (now.requestBody?.required && !old.requestBody?.required)
            this.report(where, `must now be sent a body. ${SENT}`);
        if (body(old) && body(now)) this.schema(body(old), body(now), `${where} body`, true);
        for (const [status, answer] of Object.entries(old.responses ?? {})) {
            const was = answer.content?.["application/json"]?.schema;
            if (!status.startsWith("2") || !was) continue;
            const is = now.responses?.[status]?.content?.["application/json"]?.schema;
            if (is) this.schema(was, is, `${where} answer`, false);
            else this.report(where, `no longer answers ${status} with data. ${READ}`);
        }
    }
}

/** What changed between two descriptions that an open page would feel. */
export function compare(before, after) {
    const comparison = new Comparison(before, after);
    for (const [path, item] of Object.entries(before.paths)) {
        if (FREE(path)) continue;
        for (const method of METHODS.filter((one) => one in item)) {
            const where = `${method.toUpperCase()} ${path}`;
            const now = after.paths[path]?.[method];
            if (now) comparison.operation(item[method], now, where);
            else comparison.report(where, `was in main and is gone. ${READ}`);
        }
    }
    return [...comparison.found.values()];
}

/** The exceptions in ``folder``: ``{ file, name, reason, safeFrom }``. */
export function exceptions(folder) {
    return readdirSync(folder)
        .filter((file) => file.endsWith(".json"))
        .map((file) => ({ file, ...JSON.parse(readFileSync(join(folder, file), "utf8")) }));
}

/** ``{ errors, warnings }`` as sentences, with the exceptions of the day taken off. */
export function judge(found, allowed, today) {
    const errors = [];
    const warnings = [];
    const day = (text) => Date.parse(`${text}T00:00:00Z`);
    for (const one of allowed) {
        if (!one.name || !one.reason || Number.isNaN(day(one.safeFrom)))
            errors.push(
                `${one.file} needs a "name", a "reason" and a "safeFrom" day (YYYY-MM-DD).`,
            );
        else if (day(today) - day(one.safeFrom) > DAYS_AN_EXCEPTION_LASTS * DAY)
            errors.push(`${one.file} has done its work: remove me.`);
    }
    for (const { name, said, warning } of found) {
        const sentence = `\`${name}\` ${said}`;
        const excused = allowed.find((one) => one.name === name);
        if (excused && day(today) >= day(excused.safeFrom)) continue;
        if (warning) warnings.push(sentence);
        else if (excused) errors.push(`${sentence} It is safe only from ${excused.safeFrom}.`);
        else errors.push(sentence);
    }
    return { errors, warnings };
}

function main([before, after, folder = "api/dropped"]) {
    const today = new Date().toISOString().slice(0, 10);
    const found = compare(load(before), load(after));
    const { errors, warnings } = judge(found, exceptions(folder), today);
    for (const sentence of warnings) console.log(`::warning::${sentence}`);
    for (const sentence of errors) console.log(`::error::${sentence}`);
    if (errors.length > 0) {
        console.log(
            `How to drop something on purpose: docs/ARCHITECTURE.md (${basename(folder)}/).`,
        );
        process.exitCode = 1;
    }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) main(process.argv.slice(2));
