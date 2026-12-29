/**
 * Prizes (issue #2207): what the person who collects typed, and who has won what. The app
 * holds and moves no money.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PrizeSetup, PrizesOut } from "../core/api.gen";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { CopyText } from "./CopyText";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { loadPrizes, savePrizes, type LoadedPrizes } from "./prizes-load";
import { chatText, labelOf, money, moneyLines, nameOf, resultOf } from "./prizes-words";
import { TeamTap } from "./TeamTap";
import { PrizesEdit } from "./PrizesEdit";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

type LeagueProps = TabProps & { readonly leagueId: string };

function usePrizes(props: LeagueProps) {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedPrizes | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPrizes(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return {
    loaded,
    retry: () => setAttempt((n) => n + 1),
    take: (prizes: PrizesOut) => setLoaded({ kind: "ok", prizes }),
  };
}

function League(props: LeagueProps): JSX.Element {
  const { loaded, retry, take } = usePrizes(props);
  if (loaded === null) return <Loading shape="rows">Adding up the prizes…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind !== "ok") {
    return <Problem page what="the prizes" message={loaded.message} onRetry={retry} />;
  }
  return <PrizesView {...props} prizes={loaded.prizes} onSaved={take} />;
}

function PrizesView(
  props: LeagueProps & {
    readonly prizes: PrizesOut;
    readonly onSaved: (prizes: PrizesOut) => void;
  },
): JSX.Element {
  const { prizes } = props;
  const unset = (prizes.setup ?? null) === null;
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const save = (setup: PrizeSetup): void => {
    const { fetch, serverUrl, token, platform, leagueId } = props;
    setSaving(true);
    setProblem(null);
    void savePrizes(fetch, serverUrl, token, platform, leagueId, setup).then((saved) => {
      setSaving(false);
      if (!saved.ok) return void setProblem(saved.message);
      setEditing(false);
      props.onSaved(saved.prizes);
    });
  };
  return (
    <div class="otl-page otpz">
      <section class="ots-card otl-leadcard" aria-labelledby="otpz-title">
        <h2 id="otpz-title" data-page-heading>
          {unset ? "Set up your league's prizes" : "Who has won what"}
        </h2>
        <p class="otl-note">Handcuff holds and moves no money. Only you see this page's list.</p>
        {unset || editing ? (
          <PrizesEdit
            prizes={prizes}
            saving={saving}
            problem={problem}
            onSave={save}
            onCancel={unset ? null : () => setEditing(false)}
          />
        ) : (
          <Results prizes={prizes} onEdit={() => setEditing(true)} />
        )}
      </section>
    </div>
  );
}

function Results(props: { readonly prizes: PrizesOut; readonly onEdit: () => void }): JSX.Element {
  const { prizes } = props;
  const totals = prizes.totals ?? [];
  return (
    <>
      {prizes.rows.length === 0 ? (
        <p>No prizes listed yet.</p>
      ) : (
        <ul class="otpz-rows">
          {prizes.rows.map((row) => (
            <li
              key={`${row.kind}-${row.week ?? ""}`}
              class="ot-taps"
              data-open={row.open ? "" : undefined}
            >
              <span class="otpz-what">{labelOf(row)}</span>
              <b>{money(prizes, row.amount)}</b>
              {row.winners.length > 0 && (
                <span class="otpz-discs">
                  {row.winners.map((team) => (
                    <TeamTap key={team} team={team} name={nameOf(prizes, team)} size="s" alone />
                  ))}
                </span>
              )}
              <span class="otpz-who">{resultOf(prizes, row)}</span>
            </li>
          ))}
        </ul>
      )}
      <div class="otpz-sums">
        {totals.length > 0 && (
          <div>
            <h3 class="otl-group">Won so far</h3>
            <ul class="otpz-totals">
              {totals.map((t) => (
                <li key={t.team} class="ot-taps">
                  <TeamTap team={t.team} name={nameOf(prizes, t.team)} size="s" alone />
                  <span class="otpz-name">{nameOf(prizes, t.team)}</span>
                  <b>{money(prizes, t.won)}</b>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div>
          <h3 class="otl-group">Money</h3>
          {moneyLines(prizes).map((line) => (
            <p key={line} class="otpz-money">
              {line}
            </p>
          ))}
        </div>
      </div>
      <div class="otpz-actions">
        <button type="button" class="ot-btn" onClick={props.onEdit}>
          Edit
        </button>
        <CopyText text={chatText(prizes)} label="Copy for the group chat" name="The prizes" />
      </div>
    </>
  );
}

function PrizesPanel(props: TabProps): JSX.Element {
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
  if (props.platform === "yahoo") {
    return (
      <Empty heading="Sleeper and ESPN leagues only" headingId="otpz-yahoo">
        Yahoo's scores aren't read for this page.
      </Empty>
    );
  }
  return <League {...props} leagueId={leagueId} />;
}

export const prizesTab: LeagueTab = {
  ...meta("prizes"),
  panel: (props) => <PrizesPanel {...props} />,
};
