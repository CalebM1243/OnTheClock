/**
 * The drafts after the first, a card each (#2713): the name, the date and what is left, and
 * on a tap the countdown, the person's spot, the ways to get ready and, on the day, the way
 * into the draft.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Readings } from "../site/draft-reading";
import { inUse, LeftToDo, leftFor, listAsked } from "../site/LeftToDo";
import { LeadCard } from "./Lobby";
import { useDetails, withKind, type NextLeague } from "./lobby-read";
import { draftWhen, type NextDraft } from "./next-drafts";
import type { OtherCardsProps } from "./OtherCardsLater";

const STYLES = `.otd-others > h2 { margin: 0; font-size: var(--ot-text-lg); }
.otd-others { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otd-fold summary { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-3); min-height: var(--ot-control); cursor: pointer; font-weight: 700; }
.otd-fold summary small { color: var(--ot-muted); font-weight: 400; font-size: var(--ot-text-sm); }
.otd-fold summary > span { flex: 1 1 calc(160 * var(--ot-u)); min-width: 0; overflow-wrap: anywhere; }
.otd-fold .otd-left { padding: var(--ot-space-3) 0 0; border: 0; box-shadow: none; background: none; }
.otd-clash { margin: 0; color: var(--ot-warn); font-size: var(--ot-text-sm); }`;

type One = OtherCardsProps & {
  readonly draft: NextDraft;
  readonly leagueFor: (draft: NextDraft) => NextLeague;
};

function Opened(props: One): JSX.Element {
  const { page, draft } = props;
  const league = props.leagueFor(draft);
  const { storage, token, leagueUser, readLeague, loadDay } = page;
  const details = useDetails({ storage, token, leagueUser, readLeague, loadDay }, league);
  const { loadReadings, ready } = page;
  const key = `${league.platform}:${league.leagueId}`;
  const read = loadReadings !== undefined && ready ? () => loadReadings(token, key) : undefined;
  if (details === undefined) return <p role="status">Reading this draft…</p>;
  return (
    <>
      <LeadCard
        bare
        league={withKind(storage, league)}
        details={details}
        clash={props.clashes.get(draft.leagueId)}
        onSheet={() => props.onSheet(league)}
        onFollow={page.onFollow}
      />
      <LeftToDo
        storage={storage}
        of={league.name}
        read={read}
        league={key}
        spot={details.slot}
        readToken={ready ? token : undefined}
        onBoard={(at) => props.onBoard(league, at)}
      />
    </>
  );
}

function Fold(props: One & { readonly readings: Readings | undefined }): JSX.Element {
  const { draft, page, clashes } = props;
  // Opened at the list's address, the card of the league in use is the one asked for.
  const [open, setOpen] = useState(
    () => listAsked() && inUse(page.storage, `${draft.platform ?? "sleeper"}:${draft.leagueId}`),
  );
  const left = leftFor({
    storage: page.storage,
    readings: props.readings,
    league: `${draft.platform ?? "sleeper"}:${draft.leagueId}`,
  });
  const when = draftWhen(draft, Date.now());
  const clash = clashes.get(draft.leagueId);
  return (
    <details
      class="ots-card otd-fold"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <span>{draft.name}</span>
        {when === "" ? null : <small>{when}</small>}
        {left === null || left === 0 ? null : <small>{`${left} to do`}</small>}
      </summary>
      {/* The opened card says it itself. */}
      {clash === undefined || open ? null : <p class="otd-clash">{clash}</p>}
      {open ? <Opened {...props} /> : null}
    </details>
  );
}

/** When draft rooms were last read, so a folded card counts what the opened one does. */
function useReadings({ loadReadings, token, ready }: OtherCardsProps["page"]) {
  const [readings, setReadings] = useState<Readings | undefined>(undefined);
  useEffect(() => {
    let live = true;
    if (ready) {
      void loadReadings?.(token).then((found) => {
        if (live) setReadings(found);
      });
    }
    return () => void (live = false);
  }, [loadReadings, token, ready]);
  return readings;
}

export function OtherCards(
  props: OtherCardsProps & { readonly leagueFor: (draft: NextDraft) => NextLeague },
): JSX.Element {
  const readings = useReadings(props.page);
  return (
    <section class="otd-others" aria-labelledby="otd-others-title">
      <style>{STYLES}</style>
      <h2 id="otd-others-title">Your other drafts</h2>
      {props.drafts.map((draft) => (
        <Fold key={draft.leagueId} {...props} draft={draft} readings={readings} />
      ))}
    </section>
  );
}
