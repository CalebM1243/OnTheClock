/**
 * A hand-installed copy whose folder is replaced while Chrome is closed can go on running
 * the old background script with the new pages (Chrome keeps it until the extension is
 * reloaded). The settings page asks the worker which build it is and reloads the extension
 * when it isn't this one, once per build.
 */

export const WORKER_RELOAD_KEY = "workerReload";

export interface WorkerCheckDeps {
  /** This page's build; null in builds that need no check (store and development). */
  readonly build: string | null;
  /** The worker's answer to the agreement question; rejects when none can be had. */
  readonly ask: () => Promise<unknown>;
  readonly storage: {
    get(keys: string[]): Promise<Record<string, unknown>>;
    set(items: Record<string, unknown>): Promise<void>;
  };
  readonly reload: () => void;
}

interface Mark {
  readonly build: string;
  /** The reload closes the settings page: the new worker opens it again. */
  readonly open: boolean;
}

async function mark(storage: WorkerCheckDeps["storage"]): Promise<Partial<Mark> | undefined> {
  return (await storage.get([WORKER_RELOAD_KEY]))[WORKER_RELOAD_KEY] as Partial<Mark> | undefined;
}

/** Reload the extension if the worker is from another build. True if it was asked to. */
export async function reloadOldWorker(deps: WorkerCheckDeps): Promise<boolean> {
  const { build } = deps;
  if (build === null) return false;
  const answer = await deps.ask().catch(() => undefined);
  if ((answer as { build?: unknown } | null | undefined)?.build === build) return false;
  try {
    if ((await mark(deps.storage))?.build === build) return false;
    // Kept first: without it a worker that stays old could reload forever.
    await deps.storage.set({ [WORKER_RELOAD_KEY]: { build, open: true } satisfies Mark });
  } catch {
    return false;
  }
  deps.reload();
  return true;
}

/** In the worker, as it starts: whether to open the settings page a reload closed. */
export async function reopenAfterReload(
  build: string | null,
  storage: WorkerCheckDeps["storage"],
): Promise<boolean> {
  if (build === null) return false;
  const kept = await mark(storage);
  if (kept?.build !== build || kept.open !== true) return false;
  await storage.set({ [WORKER_RELOAD_KEY]: { build, open: false } satisfies Mark });
  return true;
}
