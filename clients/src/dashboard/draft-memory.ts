/**
 * What the Draft page keeps while a draft is followed: the person's team once its report is
 * in, to show later (draft-record.ts), and their other leagues, so another one about to
 * draft can be mentioned on the live page.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import type { SleeperUserLeague } from "../core/api.gen";
import type { DraftStore } from "../core/state";
import type { LivePanelProps } from "../ui/LivePanel";
import { saveDraftRecord, whoKey } from "./draft-record-store";
import { loadLive } from "./live-later";
import { otherDraft } from "./other-draft";
import type { TextStore } from "./remembered";

/** Call after useChannel, so a new draft's channel has emptied the store before this reads
 * it. */
export function useKeptDraft(
  storage: TextStore,
  store: DraftStore,
  now: {
    readonly following: boolean;
    readonly draftId: string | null;
    readonly slot: number | null;
    readonly account:
      { readonly signedIn: boolean; readonly email: string | null } | null | undefined;
  },
): void {
  const { following, draftId, slot, account } = now;
  const who = whoKey(account?.signedIn ? account.email : null);
  useEffect(() => {
    if (!following || draftId === null) return undefined;
    let stop: (() => void) | null = null;
    let left = false;
    // Its code comes with the panel's; a lost script is the panel's to say.
    void loadLive().then(
      ({ draftRecordOf }) => {
        if (left) return;
        const keep = (): void => {
          const record = draftRecordOf(store.state, { draftId, slot, who });
          if (record !== null) saveDraftRecord(storage, record);
        };
        keep();
        stop = store.subscribe(keep);
      },
      () => undefined,
    );
    return () => {
      left = true;
      stop?.();
    };
  }, [storage, store, following, draftId, slot, who]);
}

/** Reads the saved username's leagues; left out without one, or without a way in. */
export type ReadOwn = (() => Promise<readonly SleeperUserLeague[] | null>) | undefined;

/** The leagues the Draft page read, kept while a draft is followed, so another one of
 * them about to draft can be mentioned there. A page opened straight onto a draft has
 * read none: `read` asks for them then, once. */
export function useOtherDrafts(
  following: boolean,
  read: ReadOwn,
): {
  readonly keep: (leagues: readonly SleeperUserLeague[]) => void;
  /** Signs out, and forgets them: they were that person's. */
  readonly forget: (signOut: () => void) => void;
  readonly line: (
    followed: string,
    follow: (draftId: string, leagueId: string) => void,
  ) => Pick<LivePanelProps, "otherDraft">;
} {
  const leagues = useRef<readonly SleeperUserLeague[]>([]);
  const [, setRead] = useState(0);
  const asked = useRef(false);
  const wanted = following && read !== undefined && leagues.current.length === 0;
  useEffect(() => {
    if (!wanted || asked.current) return;
    asked.current = true;
    void read().then(
      (found) => {
        // Signed out meanwhile: they were that person's.
        if (found === null || !asked.current) return;
        leagues.current = found;
        setRead((n) => n + 1);
      },
      () => undefined,
    );
  }, [wanted]);
  return {
    keep: (read) => {
      leagues.current = read;
    },
    forget: (signOut) => {
      leagues.current = [];
      asked.current = false;
      signOut();
    },
    line: (followed, follow) => ({
      otherDraft: (now) => {
        const other = otherDraft(leagues.current, followed, now);
        if (other === null) return null;
        const { name, when, draftId, leagueId } = other;
        return { name, when, onSwitch: () => follow(draftId, leagueId) };
      },
    }),
  };
}
