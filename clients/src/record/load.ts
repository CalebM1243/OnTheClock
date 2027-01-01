/** The record page's one read. Never throws. */
import type { AdviceRecordOut, PickupRecordOut } from "../core/api.gen";
import {
  ESPN_HISTORY_404,
  LOAD_TIMEOUT_MS,
  SLEEPER_404,
  UNEXPECTED,
  type Answer,
  failure,
  request,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "../league/load";

export type LoadedRecord = { readonly kind: "ok"; readonly record: AdviceRecordOut } | Failure;

function looksLikeRecord(body: unknown): body is AdviceRecordOut {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  return Array.isArray(v.weeks) && Array.isArray(v.missing) && typeof v.total === "object";
}

export function loadRecord(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
): Promise<LoadedRecord> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/advice-record`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedRecord>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikeRecord(body)
        ? { kind: "ok", record: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}

export type LoadedPickups = { readonly kind: "ok"; readonly record: PickupRecordOut } | Failure;

function looksLikePickups(body: unknown): body is PickupRecordOut {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  return Array.isArray(v.pickups) && typeof v.total === "object";
}

export function loadPickups(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
): Promise<LoadedPickups> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/pickup-record`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  const read = async (answer: Answer, sent: string): Promise<LoadedPickups> => {
    if (answer.status !== 200) return failure(answer.status, sent, notFound);
    const body = await answer.json();
    return looksLikePickups(body)
      ? { kind: "ok", record: body }
      : { kind: "problem", message: UNEXPECTED };
  };
  return request(fetchFn, baseUrl, token, path, read, LOAD_TIMEOUT_MS);
}
