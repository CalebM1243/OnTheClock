// Moves the browser's clock by FAKE_OFFSET_MS (libfaketime stalls Chromium's page loads, so
// the browser runs without it and its pages get a moved Date instead).
const offset = Number(process.env.FAKE_OFFSET_MS || 0);
let found;
try {
    found = require(require.resolve("playwright-core", { paths: [process.cwd()] }));
} catch {
    found = null;
}
if (offset && found) {
    const script = `(() => {
        const Real = globalThis.Date;
        function Moved(...a) {
            if (!new.target) return new Real(Real.now() + ${offset}).toString();
            return Reflect.construct(Real, a.length ? a : [Real.now() + ${offset}], new.target);
        }
        Moved.prototype = Real.prototype;
        Object.setPrototypeOf(Moved, Real);
        Moved.now = () => Real.now() + ${offset};
        globalThis.Date = Moved;
    })()`;
    const clean = (options = {}) => {
        const env = { ...process.env, ...options.env };
        delete env.LD_PRELOAD;
        return { ...options, env };
    };
    const moved = async (context) => (await context.addInitScript(script), context);
    for (const type of [found.chromium, found.webkit]) {
        const launch = type.launch.bind(type);
        type.launch = async (options) => {
            const browser = await launch(clean(options));
            const newContext = browser.newContext.bind(browser);
            browser.newContext = async (o) => moved(await newContext(o));
            browser.newPage = async (o) => {
                const context = await browser.newContext(o);
                const page = await context.newPage();
                page.on("close", () => void context.close().catch(() => {}));
                return page;
            };
            return browser;
        };
        const persistent = type.launchPersistentContext.bind(type);
        type.launchPersistentContext = async (dir, options) =>
            moved(await persistent(dir, clean(options)));
    }
}
