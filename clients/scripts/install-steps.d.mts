/** The install steps in the extension's zip: see install-steps.mjs. */
export function installSteps(version: string, folder: string): string;
/** The install steps, one string each (the page and the zip share them). */
export function installList(folder: string): string[];
