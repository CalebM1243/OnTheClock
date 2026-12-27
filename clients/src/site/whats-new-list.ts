/**
 * What's new, in plain words: the one list behind /app/new/. A change people will notice adds
 * its own file in whats-new/ (docs/BACKLOG.md), so two pull requests never write to the same
 * place. The file is named `YYYY-MM-DD-HHMM-a-few-words.json`, the day it went in and the
 * time (UTC) it was written, and holds `title`, `text`, `href` and `big` if it is. One that
 * is `big` also puts its day in `BIG_NEWS` (whats-new.ts), which is all that the other pages
 * load of it.
 * Every line follows docs/CLAIMS.md. No version numbers and no fixes nobody noticed.
 */
export interface WhatsNew {
  /** The day it went in, as YYYY-MM-DD. */
  readonly date: string;
  /** Six words at most. */
  readonly title: string;
  /** One sentence. */
  readonly text: string;
  readonly href: string;
  /** Puts the dot beside Account for two weeks. */
  readonly big?: boolean;
}

/** One file of whats-new/: the day comes from its name. */
export type WhatsNewFile = Omit<WhatsNew, "date">;

export const FILE_NAME = /\/(\d{4}-\d{2}-\d{2})-\d{4}-[a-z0-9-]+\.json$/;

/** The files as the list: newest first by their names. */
export function newestFirst(files: Readonly<Record<string, WhatsNewFile>>): readonly WhatsNew[] {
  return Object.entries(files)
    .sort(([a], [b]) => (a < b ? 1 : -1))
    .map(([path, held]) => {
      const date = FILE_NAME.exec(path)?.[1];
      if (date === undefined) throw new Error(`not a What's new file name: ${path}`);
      return { date, ...held };
    });
}

export const WHATS_NEW_FILES = import.meta.glob<WhatsNewFile>("./whats-new/*.json", {
  eager: true,
  import: "default",
});

/** Newest first. */
export const WHATS_NEW: readonly WhatsNew[] = newestFirst(WHATS_NEW_FILES);
