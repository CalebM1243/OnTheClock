/**
 * Who may ask for a lineup change: a page of the Handcuff server this extension is signed in
 * to, in a tab, and nobody else (issue #2010). Chrome itself lets only the addresses in the
 * manifest's `externally_connectable` through; this checks again, against the server in use.
 */
import { type HelloReply, siteRequest, type SetReply } from "../core/lineup-order";
import type { KeepRunningDeps } from "./keep-running";
import { ESPN_ORIGIN } from "./espn-access";
import { WRITE_ORIGIN } from "./espn-write";

const BOTH = { origins: [ESPN_ORIGIN, WRITE_ORIGIN] };

/** Both hosts are needed: nothing is changed that can't be read first and after. Taking it
 * back leaves the reading, which has a switch of its own. */
export const lineupAccess: KeepRunningDeps = {
  contains: () => chrome.permissions.contains(BOTH),
  request: () => chrome.permissions.request(BOTH),
  remove: () => chrome.permissions.remove({ origins: [WRITE_ORIGIN] }),
};

export const LINEUP_DENIED_TEXT =
  "Chrome did not allow it, so you still set your lineup on ESPN yourself.";

export interface Sender {
  readonly url?: string | undefined;
  readonly origin?: string | undefined;
  readonly frameId?: number | undefined;
  readonly tab?: object | undefined;
}

/** A page under /app/ of `serverUrl`, in the tab itself and not in a frame. */
export function fromOurSite(sender: Sender, serverUrl: string): boolean {
  try {
    const ours = new URL(serverUrl);
    const page = new URL(sender.url ?? "");
    return (
      sender.tab !== undefined &&
      sender.frameId === 0 &&
      sender.origin === ours.origin &&
      page.origin === ours.origin &&
      page.pathname.startsWith("/app/")
    );
  } catch {
    return false;
  }
}

export interface SiteDeps {
  /** Also when nobody is signed in: the address alone. */
  readonly serverUrl: () => Promise<string>;
  readonly signedIn: () => Promise<boolean>;
  readonly allowed: () => Promise<boolean>;
  readonly openAllow: () => void;
  readonly set: (leagueId: string, order: string) => Promise<SetReply>;
}

/** The answer to a message from a web page; undefined for one that isn't ours to answer. */
export async function answerSite(
  message: unknown,
  sender: Sender,
  deps: SiteDeps,
): Promise<HelloReply | SetReply | undefined> {
  const request = siteRequest(message);
  if (request === null || !fromOurSite(sender, await deps.serverUrl())) return undefined;
  if (request.action === "set") return deps.set(request.leagueId, request.order);
  if (request.action === "allow") deps.openAllow();
  return { signedIn: await deps.signedIn(), allowed: await deps.allowed() };
}
