/** The extension sends and reads nothing until the person has agreed on its settings page
 * (src/extension/consent.ts). Checks of everything after that step say yes here. */
export const agreeFirst = (target) =>
    target.evaluate(() =>
        globalThis.chrome.storage.local.set({ consent: { version: 1, at: Date.now() } }),
    );
