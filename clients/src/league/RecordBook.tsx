/**
 * The league's record book (issue #2202): the best single weeks, games and seasons, three of
 * each, your own best under each, and each team's best week. From the same games as
 * Rivalries. A record can be shared as a picture.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MarkOut, RecordBookOut, RecordEntriesOut } from "../core/api.gen";
import { ShareButton } from "../share/ShareButton";
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { usernameFor, type Platform } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { against, KINDS, nameThen, sourceWords, when } from "./record-words";
import { loadRecords, type LoadedRecords } from "./records-load";
import { Stale } from "./Stale";
import { Figure, TeamRow } from "./TeamRow";
import { twoColumns } from "./split-cards";
import type { LeagueTab, TabProps } from "./types";

function useRecords(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage } = props;
  const [loaded, setLoaded] = useState<LoadedRecords | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadRecords(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

function RecordBook(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { loaded, retry } = useRecords(props, props.leagueId);
  if (loaded === null) return <Loading>Reading your league's games…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="records" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the record book" message={loaded.message} onRetry={retry} />;
  }
  return <RecordsView book={loaded.book} platform={props.platform} />;
}

/** What the lead card says of this season. */
function headline(book: RecordBookOut): string {
  if (book.firstSeason === book.lastSeason) return "Records begin this year.";
  const broken = book.records.filter((r) => r.brokenThisSeason);
  if (broken.length === 0) return `No record has fallen in ${book.lastSeason}.`;
  const names = broken.map((r) => (KINDS[r.key]?.title ?? r.key).toLowerCase());
  return `Broken in ${book.lastSeason}: ${names.join(", ")}.`;
}

export function RecordsView(props: {
  readonly book: RecordBookOut;
  readonly platform: Platform;
}): JSX.Element {
  const { book, platform } = props;
  // What fell this season comes first.
  const records = [...book.records].sort(
    (a, b) => Number(b.brokenThisSeason) - Number(a.brokenThisSeason),
  );
  return (
    <div class="otl-page otlr" data-cols="">
      <Lead book={book} platform={platform} />
      <div class="otl-twocols">
        {twoColumns(records, (record) => 7 + record.top.length).map((part) => (
          <div class="otl-col" key={part[0]?.key}>
            {part.map((record) => (
              <Record key={record.key} book={book} record={record} />
            ))}
          </div>
        ))}
      </div>
      <Bests book={book} />
    </div>
  );
}

/** This season against the book. A first season has nothing to set it against, so it gets a
 * line rather than an empty card. */
function Lead(props: { readonly book: RecordBookOut; readonly platform: Platform }): JSX.Element {
  const { book, platform } = props;
  const source = sourceWords(book, platform === "espn");
  if (book.firstSeason === book.lastSeason) {
    return (
      <p class="otl-note otlr-wide" data-page-heading>
        <span>{headline(book)}</span> {source}
      </p>
    );
  }
  return (
    <section class="ots-card otl-leadcard otlr-wide" aria-labelledby="otlr-title">
      <h2 id="otlr-title" data-page-heading>
        This season
      </h2>
      <p>{headline(book)}</p>
      <p class="otl-note">{source}</p>
    </section>
  );
}

function Record(props: {
  readonly book: RecordBookOut;
  readonly record: RecordEntriesOut;
}): JSX.Element | null {
  const { book, record } = props;
  const kind = KINDS[record.key];
  const [first, ...rest] = record.top;
  // A record of a newer server, which this page has no name for.
  if (kind === undefined || first === undefined) return null;
  const said = against(book, first);
  return (
    <section class="ots-card" aria-labelledby={`otlr-${record.key}`}>
      <h2 id={`otlr-${record.key}`}>{kind.title}</h2>
      {record.brokenThisSeason && <p class="otl-note">New this season.</p>}
      <p class="otlr-big">{kind.value(first.value)}</p>
      <p class="otlr-who">{nameThen(book, first.team, first.season)}</p>
      <p class="otlr-when">{[when(first), said].filter((s) => s !== "").join(" · ")}</p>
      {rest.length > 0 && (
        <ol class="otlr-next" start={2}>
          {rest.map((mark) => (
            <li key={`${mark.team}-${mark.season}-${mark.week ?? 0}`}>
              {kind.value(mark.value)}, {nameThen(book, mark.team, mark.season)}, {when(mark)}
            </li>
          ))}
        </ol>
      )}
      <Yours record={record} />
      <ShareButton
        load={() => import("../share/sheets").then((m) => m.RecordSheet)}
        sheet={{ book, recordKey: record.key, mark: first }}
        label="Share"
      />
    </section>
  );
}

/** The person's own best, unless the record is theirs. */
function Yours({ record }: { readonly record: RecordEntriesOut }): JSX.Element | null {
  const { yours } = record;
  const kind = KINDS[record.key];
  const holder: MarkOut | undefined = record.top[0];
  if (yours === null || kind === undefined || holder === undefined) return null;
  if (yours.team === holder.team) return null;
  return (
    <p class="otlr-yours">
      Yours: {kind.value(yours.value)}, {when(yours)}
    </p>
  );
}

function Bests({ book }: { readonly book: RecordBookOut }): JSX.Element {
  return (
    <section class="ots-card otlr-wide" aria-labelledby="otlr-bests">
      <h2 id="otlr-bests">Best week of each team</h2>
      <ol class="otl-teams">
        {book.teamBests.map((mark, i) => (
          <li key={mark.team} data-mine={mark.team === book.myTeam ? "" : undefined}>
            <TeamRow
              team={mark.team}
              name={nameThen(book, mark.team, mark.season)}
              place={i + 1}
              right={<Figure>{mark.value.toFixed(2)}</Figure>}
            >
              <span class="otl-team-sub">{when(mark)}</span>
            </TeamRow>
          </li>
        ))}
      </ol>
    </section>
  );
}

function RecordPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  return <RecordBook {...props} leagueId={leagueId} />;
}

export const recordsTab: LeagueTab = {
  ...meta("records"),
  panel: (props) => <RecordPanel {...props} />,
};
