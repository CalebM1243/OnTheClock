// Which small faults in one TypeScript file would the tests not notice?
//
//   cd clients
//   node scripts/try-faults.mjs src/dashboard/next-drafts.ts [--changed]
//
// It puts one fault at a time into a copy of clients/ and runs the tests of that file
// against it, several at once. The checkout is never written to. It is try_faults.py
// (.github/scripts) for the pages; docs/TRY_FAULTS.md says how to read it.
import { spawn, spawnSync } from "node:child_process";
import {
    cpSync,
    existsSync,
    globSync,
    mkdirSync,
    mkdtempSync,
    readdirSync,
    readFileSync,
    realpathSync,
    rmSync,
    statSync,
    symlinkSync,
    writeFileSync,
} from "node:fs";
import { availableParallelism, tmpdir } from "node:os";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import ts from "typescript";

const AT_ONCE = Math.min(4, availableParallelism());
const CHANGED_MOST = 40;
const SHORTEST_LIMIT_MS = 15_000;
const BASELINE_LIMIT_MS = 900_000;
const NOT_COPIED = new Set([".git", "node_modules", "dist", "coverage", "test-results"]);
const EXTENSIONS = ["", ".ts", ".tsx", ".mjs", ".js", "/index.ts", "/index.tsx"];

const K = ts.SyntaxKind;
const SWAPPED = new Map([
    [K.LessThanToken, "<="],
    [K.LessThanEqualsToken, "<"],
    [K.GreaterThanToken, ">="],
    [K.GreaterThanEqualsToken, ">"],
    [K.EqualsEqualsEqualsToken, "!=="],
    [K.ExclamationEqualsEqualsToken, "==="],
    [K.EqualsEqualsToken, "!="],
    [K.ExclamationEqualsToken, "=="],
    [K.AmpersandAmpersandToken, "||"],
    [K.BarBarToken, "&&"],
    [K.PlusToken, "-"],
    [K.MinusToken, "+"],
]);

/** Said to the person as it is. */
class CannotRun extends Error {}

/** A `+` that joins words is not a sum. */
function joinsWords(node) {
    if (ts.isStringLiteralLike(node) || ts.isTemplateExpression(node)) return true;
    if (ts.isParenthesizedExpression(node)) return joinsWords(node.expression);
    return (
        ts.isBinaryExpression(node) &&
        node.operatorToken.kind === K.PlusToken &&
        (joinsWords(node.left) || joinsWords(node.right))
    );
}

/** Parts no fault goes into: types, imports, styles and log calls. */
function leftAlone(node) {
    if (ts.isTypeNode(node) || ts.isImportDeclaration(node)) return true;
    if (ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node)) return true;
    if (ts.isExportDeclaration(node)) return true;
    if (ts.isJsxAttribute(node)) return node.name.getText() === "style";
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
        const on = node.expression.expression.getText();
        return /(^|\.)_?(console|log|logger)$/i.test(on);
    }
    return false;
}

/** What `node` can be turned into, or undefined. */
function changed(node, file) {
    const text = (part) => part.getText(file);
    if (ts.isBinaryExpression(node)) {
        const kind = node.operatorToken.kind;
        const to = SWAPPED.get(kind);
        if (to === undefined || (kind === K.PlusToken && joinsWords(node))) return undefined;
        return `(${text(node.left)} ${to} ${text(node.right)})`;
    }
    if (ts.isPrefixUnaryExpression(node) && node.operator === K.ExclamationToken)
        return `(${text(node.operand)})`;
    if (node.kind === K.TrueKeyword) return "false";
    if (node.kind === K.FalseKeyword) return "true";
    if (ts.isNumericLiteral(node)) {
        const value = Number(node.text);
        return Number.isInteger(value) && value <= 100 ? String(value + 1) : undefined;
    }
    return undefined;
}

const parses = (source, fileName) =>
    ts.transpileModule(source, {
        fileName,
        reportDiagnostics: true,
        compilerOptions: { jsx: ts.JsxEmit.Preserve, target: ts.ScriptTarget.ESNext },
    }).diagnostics?.length === 0;

/** Every fault that can be put into `source`, in the order of the file. */
export function faultsIn(source, fileName = "file.tsx") {
    const file = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true);
    const found = [];
    const walk = (node) => {
        if (leftAlone(node)) return;
        const after = changed(node, file);
        if (after !== undefined) {
            const start = node.getStart(file);
            const end = node.getEnd();
            if (parses(source.slice(0, start) + after + source.slice(end), fileName))
                found.push({
                    start,
                    end,
                    before: source.slice(start, end),
                    after,
                    line: file.getLineAndCharacterOfPosition(start).line + 1,
                    lastLine: file.getLineAndCharacterOfPosition(end).line + 1,
                });
        }
        ts.forEachChild(node, walk);
    };
    walk(file);
    return found.sort((a, b) => a.start - b.start || a.end - b.end);
}

/** The same `seed` picks the same ones. */
function sample(all, count, seed) {
    let state = seed >>> 0;
    const random = () => {
        state = (state + 0x6d2b79f5) >>> 0;
        let t = Math.imul(state ^ (state >>> 15), state | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const left = [...all];
    const chosen = [];
    while (chosen.length < count && left.length > 0)
        chosen.push(...left.splice(Math.floor(random() * left.length), 1));
    return chosen.sort((a, b) => a.start - b.start || a.end - b.end);
}

function git(folder, ...args) {
    const done = spawnSync("git", args, {
        cwd: folder,
        encoding: "utf8",
        timeout: 60_000,
        maxBuffer: 64 * 1024 * 1024,
    });
    return done.status === 0 ? done.stdout : undefined;
}

/** The folder the tests run in: the nearest one above with a package.json. */
function projectOf(file) {
    for (let folder = dirname(file); ; folder = dirname(folder)) {
        if (existsSync(join(folder, "package.json"))) return folder;
        if (folder === dirname(folder)) throw new CannotRun("no package.json above the file");
    }
}

/** The file an import in `from` means, when it is one of ours. */
function importsOf(from) {
    const { importedFiles } = ts.preProcessFile(readFileSync(from, "utf8"), true, true);
    return importedFiles.flatMap(({ fileName }) => {
        if (!fileName.startsWith(".")) return [];
        const to = resolve(dirname(from), fileName.replace(/\?.*$/, ""));
        const found = EXTENSIONS.map((ending) => to + ending).find(
            (path) => existsSync(path) && statSync(path).isFile(),
        );
        return found ? [found] : [];
    });
}

/**
 * The test files that import the file itself. When none does, those that reach it through
 * other files (what `vitest related` would run; that command itself fails a test that
 * passes under `vitest run`).
 */
export function testsOf(file, project) {
    const seen = new Map();
    const imports = (path) => {
        if (!seen.has(path)) seen.set(path, importsOf(path));
        return seen.get(path);
    };
    const reaches = (from, been) =>
        imports(from).some((to) => {
            if (to === file) return true;
            if (been.has(to) || !/\.(tsx?|mjs|js)$/.test(to)) return false;
            been.add(to);
            return reaches(to, been);
        });
    const all = globSync("tests/**/*.test.{ts,tsx}", { cwd: project }).sort();
    const direct = all.filter((test) => imports(join(project, test)).includes(file));
    if (direct.length > 0) return direct;
    return all.filter((test) => reaches(join(project, test), new Set()));
}

/** The lines of `file` that differ from where this branch left main. */
function changedLines(file) {
    const folder = dirname(file);
    const base =
        git(folder, "merge-base", "origin/main", "HEAD") ??
        git(folder, "merge-base", "main", "HEAD");
    if (base === undefined)
        throw new CannotRun("--changed needs a git checkout with main to compare against");
    const lines = new Set();
    if (git(folder, "ls-files", "--error-unmatch", file) === undefined) {
        readFileSync(file, "utf8")
            .split("\n")
            .forEach((_, i) => lines.add(i + 1));
        return lines;
    }
    const diff = git(folder, "diff", "-U0", "--no-ext-diff", base.trim(), "--", file) ?? "";
    for (const row of diff.split("\n")) {
        if (!row.startsWith("@@")) continue;
        const [first, count = "1"] = row.split(" ")[2].slice(1).split(",");
        for (let i = 0; i < Number(count); i += 1) lines.add(Number(first) + i);
    }
    return lines;
}

const link = (from, to) => {
    // Windows makes a link to a folder without extra rights only as a junction.
    if (statSync(from).isDirectory()) symlinkSync(from, to, "junction");
    else cpSync(from, to);
};

/**
 * A copy of the project at the same place under `to` as it has under `top`. What lies
 * beside it (some tests read docs/ and backend/) and node_modules are links.
 */
function copyProject(top, project, to) {
    const inside = relative(top, project);
    const copy = join(to, inside);
    mkdirSync(copy, { recursive: true });
    const listed = git(project, "ls-files", "-z", "--cached", "--others", "--exclude-standard");
    if (listed === undefined)
        cpSync(project, copy, {
            recursive: true,
            filter: (path) => path === project || !NOT_COPIED.has(path.split(sep).at(-1)),
        });
    else
        for (const name of listed.split("\0")) {
            const source = join(project, name);
            if (name === "" || !existsSync(source) || statSync(source).isDirectory()) continue;
            mkdirSync(dirname(join(copy, name)), { recursive: true });
            cpSync(source, join(copy, name));
        }
    // Every folder on the way down: link what the copy has no part of.
    let real = top;
    let made = to;
    for (const step of inside.split(sep).filter(Boolean)) {
        for (const name of readdirSync(real))
            if (name !== step && !NOT_COPIED.has(name)) link(join(real, name), join(made, name));
        real = join(real, step);
        made = join(made, step);
    }
    link(join(project, "node_modules"), join(copy, "node_modules"));
    return copy;
}

/** Runs vitest, and can stop every run it started. */
function runner() {
    const running = new Set();
    let stopped = false;
    const kill = (child) => {
        if (process.platform === "win32")
            spawnSync("taskkill", ["/T", "/F", "/PID", String(child.pid)], { timeout: 30_000 });
        else
            try {
                process.kill(-child.pid, "SIGKILL"); // its process group: what it started too
            } catch {
                // already gone
            }
    };
    return {
        stop() {
            stopped = true;
            running.forEach(kill);
        },
        /** `code` is null when it ran longer than `limit`. */
        vitest(folder, args, limit) {
            if (stopped) return Promise.resolve({ code: 1, said: "" });
            const bin = join(folder, "node_modules/vitest/vitest.mjs");
            const child = spawn(process.execPath, [bin, ...args, "--bail=1", "--maxWorkers=1"], {
                cwd: folder,
                env: { ...process.env, CI: "1" },
                stdio: ["ignore", "pipe", "pipe"],
                detached: process.platform !== "win32",
            });
            running.add(child);
            let said = "";
            const hear = (chunk) => (said = (said + chunk).slice(-20_000));
            child.stdout.on("data", hear);
            child.stderr.on("data", hear);
            let late = false;
            const timer = setTimeout(() => {
                late = true;
                kill(child);
            }, limit);
            return new Promise((done) => {
                child.on("close", (code) => {
                    clearTimeout(timer);
                    kill(child); // anything it left behind
                    running.delete(child);
                    done({ code: late ? null : (code ?? 1), said });
                });
            });
        },
    };
}

function pick(options, file, source) {
    let faults = faultsIn(source, file);
    let count = options.count === undefined ? undefined : Number(options.count);
    if (options.changed) {
        const lines = changedLines(file);
        faults = faults.filter((f) => [...lines].some((n) => n >= f.line && n <= f.lastLine));
        count = Math.min(count ?? CHANGED_MOST, CHANGED_MOST);
    }
    return sample(faults, count ?? 25, Number(options.seed ?? 1));
}

async function tryFaults(path, options, run, temp) {
    if (!/\.(tsx?|mjs|js)$/.test(path ?? "") || !existsSync(path))
        throw new CannotRun("name one TypeScript file");
    const file = realpathSync(path);
    const project = projectOf(file);
    const top = realpathSync(git(project, "rev-parse", "--show-toplevel")?.trim() ?? project);
    const source = readFileSync(file, "utf8");
    const faults = pick(options, file, source);
    if (faults.length === 0) {
        console.log("No line here can take a fault. Nothing to try.");
        return;
    }
    const tests =
        options.tests?.map((test) => relative(project, resolve(test))) ?? testsOf(file, project);
    if (tests.length === 0)
        throw new CannotRun("no test is found for this file; give them with --tests");
    const args = ["run", ...tests.map((test) => test.split(sep).join("/"))];

    const copies = [copyProject(top, project, join(temp, "0"))];
    console.log(`Running ${tests.length} test files without a fault first.`);
    const started = Date.now();
    const first = await run.vitest(copies[0], args, BASELINE_LIMIT_MS);
    if (first.code !== 0)
        throw new CannotRun(
            `the tests fail without any fault, so stopping:\n${first.said.slice(-3000)}`,
        );
    const took = Date.now() - started;
    const limit = Math.max(3 * took, SHORTEST_LIMIT_MS);
    console.log(
        `They pass in ${Math.round(took / 1000)} s. Trying ${faults.length} faults, ${AT_ONCE} at a time.`,
    );
    while (copies.length < Math.min(AT_ONCE, faults.length))
        copies.push(copyProject(top, project, join(temp, String(copies.length))));

    const left = [...faults];
    const missed = [];
    let done = 0;
    const lane = async (copy) => {
        const target = join(copy, relative(project, file));
        for (let fault = left.shift(); fault !== undefined; fault = left.shift()) {
            writeFileSync(
                target,
                source.slice(0, fault.start) + fault.after + source.slice(fault.end),
            );
            const { code } = await run.vitest(copy, args, limit);
            writeFileSync(target, source);
            if (code === 0) missed.push(fault);
            done += 1;
            console.log(`  ${done} of ${faults.length}, ${missed.length} not noticed`);
        }
    };
    await Promise.all(copies.map(lane));

    const shown = relative(top, file).split(sep).join("/");
    console.log(`\n${missed.length} of ${faults.length} faults were not noticed.`);
    for (const fault of missed.sort((a, b) => a.start - b.start || a.end - b.end))
        console.log(
            `\n${shown}:${fault.line}\n  before: ${fault.before.replace(/\s+/g, " ")}\n  after:  ${fault.after.replace(/\s+/g, " ")}`,
        );
}

async function main() {
    const { values, positionals } = parseArgs({
        allowPositionals: true,
        options: {
            count: { type: "string" },
            seed: { type: "string" },
            tests: { type: "string", multiple: true },
            changed: { type: "boolean" },
        },
    });
    // `--tests a b`: parseArgs gives the option one value and leaves the rest beside the file.
    const [path, ...more] = positionals;
    if (more.length > 0) {
        if (!values.tests) throw new CannotRun("name one file at a time");
        values.tests.push(...more);
    }
    const run = runner();
    const temp = realpathSync(mkdtempSync(join(tmpdir(), "try-faults-")));
    // Links are removed as links: nothing they point to is touched.
    const clear = () => rmSync(temp, { recursive: true, force: true, maxRetries: 3 });
    for (const signal of ["SIGINT", "SIGTERM"])
        process.on(signal, () => {
            run.stop();
            clear();
            console.error("Stopped. Nothing in the checkout was changed.");
            process.exit(130);
        });
    try {
        await tryFaults(path, values, run, temp);
    } finally {
        run.stop();
        clear();
    }
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url))
    main().catch((error) => {
        console.error(error instanceof CannotRun ? error.message : error);
        process.exitCode = 2;
    });
