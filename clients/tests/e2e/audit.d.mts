import type { Server } from "node:http";

/** A folder served as it is, with index.html for any path that is no file. */
export function serve(folder: string): Promise<Server>;
