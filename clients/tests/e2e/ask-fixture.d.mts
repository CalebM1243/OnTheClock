import type { LineupOut } from "../../src/core/api.gen";
import type { FoundName } from "../../src/site/find-names";

type Man = FoundName;
export const MEN: Readonly<
    Record<"gibbs" | "bijan" | "kittle" | "pacheco" | "tuten" | "aj" | "chaseB", Man>
>;
export const LEAGUE: string;
export function askAnswer(url: string, body: string | null): unknown;
export function lineup(): LineupOut;
