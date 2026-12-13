/**
 * Reloads an unpacked development build of the extension by itself once it has been
 * rebuilt, so nobody has to press "reload" on chrome://extensions after each merge.
 *
 * How: a development build (`npm run build:extension`) bakes a fresh build id into the
 * worker and writes the same id, last of all its files, to `dev-build.txt`. Chrome
 * reads an unpacked extension's files from disk each time they are fetched, but keeps
 * running the worker it loaded. So when the file's id is no longer the worker's own,
 * the folder holds a newer build, and `chrome.runtime.reload()` loads it.
 *
 * Never while a draft page is open: a reload cuts every open page's link to the
 * extension, and the panel would go dead mid-draft. It waits until no draft page is
 * connected and no draft page is open in any tab (after a worker restart the pages
 * are open but not yet reconnected; a development build asks for the `tabs`
 * permission to see them). A store build (`npm run build:extension:store`) has no id, no file, no alarm
 * permission, and never reloads.
 *
 * At most one reload per build on disk: the id it reloaded for is kept, and if the
 * worker comes back still not running that build (a copy of the folder that is out of
 * step, a browser that kept the old worker), it stays as it is instead of reloading
 * over and over.
 */

/** The file a development build writes its id to. */
export const DEV_BUILD_FILE = "dev-build.txt";
/** The alarm that wakes the worker to look (Chrome lets an unpacked extension's
 * alarm fire as often as it likes; the period here is a choice, not a floor). */
export const DEV_RELOAD_ALARM = "ontheclock-dev-reload";
export const DEV_RELOAD_MINUTES = 0.5;
/** The draft pages, as `chrome.tabs.query` patterns: an open one holds a reload. */
export const DRAFT_PAGE_PATTERNS = [
  "https://sleeper.com/draft/*",
  "https://sleeper.app/draft/*",
  "https://fantasy.espn.com/football/draft*",
];
/** Where, in `chrome.storage.local`, the build it last reloaded for is kept. */
export const DEV_RELOAD_KEY = "devReloadedFor";

/** A build id as the build writes it: short, plain characters. Anything else (a
 * half-written file, something else entirely) is not an id. */
const BUILD_ID = /^[a-z0-9-]{4,64}$/;

export interface DevReloadDeps {
  /** The id baked into the running worker; null in a store build. */
  readonly builtAs: string | null;
  /** The text of `dev-build.txt` on disk now; null when it can't be read (the folder
   * is being rebuilt, or the file isn't there). */
  readonly readBuildFile: () => Promise<string | null>;
  /** True while any draft page is open: connected to the worker, or merely open in a
   * tab (a worker that has just restarted has no links yet; the pages reconnect up
   * to half a minute later). An answer that can't be had counts as busy. */
  readonly busy: () => boolean | Promise<boolean>;
  /** The build on disk it last reloaded for, kept across reloads; null if none. */
  readonly lastReloadFor: () => Promise<string | null>;
  readonly rememberReloadFor: (buildId: string) => Promise<void>;
  readonly reload: () => void;
  readonly log: (text: string) => void;
}

export type DevReloadOutcome = "off" | "same" | "waiting" | "reloading" | "stuck";

export class DevReloader {
  private reloading = false;
  private stuck = false;
  private checking: Promise<DevReloadOutcome> | null = null;

  constructor(private readonly deps: DevReloadDeps) {}

  /** True in a development build: only then is anything ever looked at. */
  get enabled(): boolean {
    return this.deps.builtAs !== null;
  }

  /** Look at the folder once, and reload if it holds a newer build and no draft page
   * is open. Checks that overlap share one look. */
  check(): Promise<DevReloadOutcome> {
    this.checking ??= this.look().finally(() => {
      this.checking = null;
    });
    return this.checking;
  }

  private async isBusy(): Promise<boolean> {
    try {
      return await this.deps.busy();
    } catch {
      return true;
    }
  }

  private async look(): Promise<DevReloadOutcome> {
    const builtAs = this.deps.builtAs;
    if (builtAs === null) return "off";
    if (this.reloading) return "reloading";
    let text: string | null;
    try {
      text = await this.deps.readBuildFile();
    } catch {
      text = null;
    }
    const onDisk = text?.trim() ?? "";
    if (!BUILD_ID.test(onDisk) || onDisk === builtAs) return "same";
    if (await this.isBusy()) return "waiting";
    if ((await this.deps.lastReloadFor().catch(() => null)) === onDisk) {
      if (!this.stuck) {
        this.stuck = true;
        this.deps.log(
          `reloaded for build ${onDisk} once already and still runs ${builtAs}: not again (reload it on chrome://extensions)`,
        );
      }
      return "stuck";
    }
    // A page may have opened while it looked.
    if (await this.isBusy()) return "waiting";
    this.reloading = true;
    // If it can't be kept, don't reload: without it a mismatch could reload forever.
    try {
      await this.deps.rememberReloadFor(onDisk);
    } catch {
      this.reloading = false;
      return "stuck";
    }
    this.deps.log(`a newer build is on disk (${onDisk}, running ${builtAs}): reloading`);
    this.deps.reload();
    return "reloading";
  }
}
