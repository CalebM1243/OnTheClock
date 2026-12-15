/**
 * The text behind the panel's "Copy diagnostics" button: what a person can paste into a
 * bug report when the panel can't connect. It names the server (scheme, host and port
 * only), the build, how the connection stands, and how the picks feed to the server went.
 * It never holds the access key, a sign-in, a path, a query or a draft id.
 */
import type { ChannelStatus } from "./channel";
import { waitingReason } from "./view";

/** What the worker tells the page about itself (the page never holds the key). */
export interface WorkerFacts {
  /** The server's address as scheme, host and port. */
  readonly server: string;
  /** How the Sleeper feed went, or "not used" (ESPN, no feed). */
  readonly feed: string;
}

export interface DiagnosticsInput {
  readonly status: ChannelStatus;
  readonly facts: WorkerFacts | null;
  /** The extension's version (from its manifest). */
  readonly build: string;
  readonly site: "sleeper" | "espn" | "other";
  readonly now: Date;
}

/** Only scheme://host[:port] of an address: no user, password, path or query. */
export function originOf(address: string): string {
  try {
    return new URL(address).origin;
  } catch {
    return "(not a valid address)";
  }
}

function connection(status: ChannelStatus): string[] {
  switch (status.phase) {
    case "waiting":
      return [
        `connection: waiting to retry (try ${status.attempt})`,
        `close code: ${status.code ?? "none"}`,
        `reason: ${waitingReason(status.code)}`,
        `server said: ${status.why === "" ? "(nothing)" : scrub(status.why)}`,
      ];
    case "stopped":
      return [
        `connection: stopped (${status.reason})`,
        `detail: ${status.detail === "" ? "(none)" : scrub(status.detail)}`,
      ];
    case "connecting":
      return [`connection: connecting (try ${status.attempt})`];
    default:
      return [`connection: ${status.phase}`];
  }
}

/** Text from outside (a server's close reason, a stop detail) with every
 * secret-looking run removed (long tokens, bearer headers) as a second line of defence.
 * Applied to those lines only: the server's address is a long run too, and is the most
 * useful line to keep. */
export function scrub(text: string): string {
  return text
    .replace(/Bearer\s+\S+/gi, "Bearer [removed]")
    .replace(/[A-Za-z0-9_\-.]{24,}/g, "[removed]");
}

export function buildDiagnostics(input: DiagnosticsInput): string {
  const { status, facts } = input;
  const lines = [
    "OnTheClock diagnostics",
    `time: ${input.now.toISOString()}`,
    `build: ${input.build}`,
    `page: ${input.site}`,
    `server: ${facts === null ? "(the extension has not said yet)" : facts.server}`,
    ...connection(status),
    `picks feed: ${facts === null ? "(unknown)" : facts.feed}`,
  ];
  return lines.join("\n");
}
