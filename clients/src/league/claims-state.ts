/** The sheet's list: kept on the device as it changes, and who has each player in it now. */
import { useEffect, useState } from "preact/hooks";

import type { PlayerOwner, WaiverAdvice } from "../core/api.gen";
import { loadOwners, type OwnersOf } from "../site/owners";
import { keepClaims, keptClaims } from "./claims-keep";
import { addLine, changeLine, moveLine, removeLine, type ClaimLine, untie } from "./claims-model";
import { suggestedLines } from "./claims-start";
import type { Whose } from "./marked-done";

export function useClaims(whose: Whose, advice: WaiverAdvice) {
  const [kept] = useState(() => keptClaims(whose, advice.week));
  const [lines, setLines] = useState<readonly ClaimLine[]>(
    () => kept?.lines ?? suggestedLines(advice),
  );
  const [typed, setTyped] = useState<readonly string[]>(kept?.typed ?? []);
  const [untied, setUntied] = useState<readonly string[]>([]);
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    if (touched) keepClaims(whose, advice.week, { lines, typed });
  }, [lines, typed, touched]);
  const put = (next: ReturnType<typeof untie>): void => {
    setTouched(true);
    setLines(next.lines);
    setUntied(next.untied);
  };
  const same = (next: readonly ClaimLine[]) => put({ lines: next, untied: [] });
  return {
    lines,
    typed,
    untied,
    add: (line: ClaimLine) => same(addLine(lines, line)),
    change: (id: string, changes: Partial<Omit<ClaimLine, "id">>) =>
      same(changeLine(lines, id, changes)),
    move: (id: string, to: number) => put(moveLine(lines, id, to)),
    remove: (id: string) => put(removeLine(lines, id)),
    tick: (id: string) => {
      setTouched(true);
      setTyped((was) => (was.includes(id) ? was.filter((x) => x !== id) : [...was, id]));
    },
    /** Back to nothing: the next opening starts from the suggestions again. */
    clear: () => {
      keepClaims(whose, advice.week, null);
      setTouched(false);
      setLines([]);
      setTyped([]);
      setUntied([]);
    },
  };
}

export function useOwners(
  of: OwnersOf | null,
  lines: readonly ClaimLine[],
): ReadonlyMap<string, PlayerOwner> {
  const [owners, setOwners] = useState<ReadonlyMap<string, PlayerOwner>>(new Map());
  const ids = lines.map((l) => l.id).join(",");
  useEffect(() => {
    if (of === null || ids === "") return undefined;
    let live = true;
    void loadOwners(of, ids.split(",")).then((found) => {
      if (live) setOwners(found);
    });
    return () => {
      live = false;
    };
  }, [ids, of?.leagueId, of?.token]);
  return owners;
}
