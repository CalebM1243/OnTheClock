/**
 * The settings page's switch "Keep my ESPN leagues current when Chrome is closed".
 *
 * Chrome's `background` permission makes Chrome start when the person signs in to the
 * computer and keep running, with no window, in the tray; the background reads of
 * espn-background.ts then go on while every window is closed. It is an **optional**
 * permission, off at first: turning the switch on asks for it (from the click, which
 * Chrome requires) and turning it off gives it back. Nothing is kept anywhere else: the
 * permission is the switch.
 */

export const BACKGROUND_PERMISSION = "background";

export interface KeepRunningDeps {
  /** Whether the permission is granted now. */
  readonly contains: () => Promise<boolean>;
  /** Ask for it. Must be called straight from the click. */
  readonly request: () => Promise<boolean>;
  /** Give it back. */
  readonly remove: () => Promise<boolean>;
}

export interface KeepRunningResult {
  /** The switch's state after the attempt. */
  readonly on: boolean;
  /** What to tell the person; empty when all went as asked. */
  readonly message: string;
}

export const DENIED_TEXT =
  "Chrome did not allow it, so your leagues are still only kept current while Chrome is open.";
export const FAILED_TEXT = "Chrome could not change this. Try again, or use chrome://extensions.";

/** Whether the switch is on: the permission is granted. */
export async function isOn(deps: KeepRunningDeps): Promise<boolean> {
  return deps.contains().catch(() => false);
}

/** Turn on: ask Chrome. "No" (or an error) leaves it off, with a line saying so. */
export async function turnOn(
  deps: KeepRunningDeps,
  denied = DENIED_TEXT,
): Promise<KeepRunningResult> {
  // The request comes first, with nothing awaited before it: Chrome wants the click.
  const asked = deps.request().then(
    (granted) => ({ granted, failed: false }),
    () => ({ granted: false, failed: true }),
  );
  const { granted, failed } = await asked;
  if (granted) return { on: true, message: "" };
  return { on: await isOn(deps), message: failed ? FAILED_TEXT : denied };
}

/** Turn off: give the permission back. If Chrome keeps it, the switch stays on. */
export async function turnOff(deps: KeepRunningDeps): Promise<KeepRunningResult> {
  const removed = await deps.remove().catch(() => false);
  const on = await isOn(deps);
  return { on, message: removed || !on ? "" : FAILED_TEXT };
}

/** Whether the switch is shown: the ESPN reading is on, and at least one league is kept up
 * to date or the permission is already on (so it can always be taken back). With the
 * reading off the switch goes away and the permission is given back (see options.ts). */
export function switchShown(
  leagues: readonly { readonly stopped: boolean }[],
  permissionOn: boolean,
  reading: boolean,
): boolean {
  return reading && (permissionOn || leagues.some((league) => !league.stopped));
}
