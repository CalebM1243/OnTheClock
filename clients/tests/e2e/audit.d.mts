import type { Server } from "node:http";

/** A folder served as it is, with index.html for any path that is no file. */
export function serve(folder: string): Promise<Server>;

/** Runs the jobs given to it, at most `count` at a time, in the order given. */
export function lanes(count: number): <T>(job: () => Promise<T>) => Promise<T>;
