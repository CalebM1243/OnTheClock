/**
 * Touchdown luck (issue #2208): who has scored more or fewer touchdowns than an average
 * player would have from the same spots. Something to read, not advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch, Loaded } from "../keepers/load";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { askLuck, GROUPS, type Group, type TouchdownLuckOut, type Weeks } from "./load";
import { useRosters, type Rosters } from "./mine";
import { Table } from "./Table";

export interface TouchdownsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

/** The answer for what is chosen: only the one asked for it is ever shown. */
function useLuck(
  props: TouchdownsAppProps,
  token: string,
  group: Group,
  weeks: Weeks,
  waiting: boolean,
) {
  const { fetch, serverUrl } = props;
  const [got, setGot] = useState<{ question: string; result: Loaded<TouchdownLuckOut> }>();
  const [attempt, setAttempt] = useState(0);
  const question = `${group}|${weeks}|${token}|${attempt}`;
  useEffect(() => {
    if (waiting) return undefined;
    let live = true;
    void askLuck(fetch, serverUrl, token, group, weeks).then((result) => {
      if (live) setGot({ question, result });
    });
    return () => {
      live = false;
    };
  }, [question, waiting]);
  return {
    result: got?.question === question ? got.result : null,
    retry: (): void => setAttempt((n) => n + 1),
  };
}

export function TouchdownsApp(props: TouchdownsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [group, setGroup] = useState<Group>("all");
  const [weeks, setWeeks] = useState<Weeks>("season");
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  const { result, retry } = useLuck(props, token, group, weeks, signedOut);
  const rosters = useRosters(props.fetch, props.serverUrl, token, storage, signedOut);
  useEffect(() => {
    if (result?.kind === "needs-key") setLocked(true);
  }, [result]);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="touchdowns" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} back heading="Touchdown luck" line="Scored against chances." />
      <section class="ots-card">
        <p>
          Expected is what an average player scores from the same spots on the field. A gap often
          evens out. It doesn&apos;t say when, and our projections don&apos;t use it. Good players
          can beat the average for years.
        </p>
        <Choices group={group} weeks={weeks} onGroup={setGroup} onWeeks={setWeeks} />
      </section>
      {result === null && <Loading shape="rows">Reading the season…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the touchdown numbers" message={result.message} onRetry={retry} />
      )}
      {result?.kind === "ok" && <Both out={result.value} weeks={weeks} rosters={rosters} />}
      <p class="otl-note">
        Expected touchdowns by ffopportunity (ffverse), from nflverse play data, under CC BY-SA 4.0.
        These tables are shared under the same licence.
      </p>
      <p class="ot-td-credit">
        <a href="https://github.com/ffverse/ffopportunity">About ffopportunity</a>
        <a href="https://creativecommons.org/licenses/by-sa/4.0/">The licence</a>
      </p>
      <SiteFooter from="touchdowns" />
    </div>
  );
}

function Choices(props: {
  readonly group: Group;
  readonly weeks: Weeks;
  readonly onGroup: (group: Group) => void;
  readonly onWeeks: (weeks: Weeks) => void;
}): JSX.Element {
  return (
    <div class="ot-td-choices">
      <label>
        Who
        <select
          value={props.group}
          onChange={(e) => props.onGroup((e.target as HTMLSelectElement).value as Group)}
        >
          {GROUPS.map(([value, words]) => (
            <option key={value} value={value}>
              {words}
            </option>
          ))}
        </select>
      </label>
      <label>
        Weeks
        <select
          value={props.weeks}
          onChange={(e) => props.onWeeks((e.target as HTMLSelectElement).value as Weeks)}
        >
          <option value="season">The season</option>
          <option value="4">The last four</option>
        </select>
      </label>
    </div>
  );
}

function Both(props: {
  readonly out: TouchdownLuckOut;
  readonly weeks: Weeks;
  readonly rosters: Rosters | null;
}): JSX.Element {
  const { out } = props;
  const rows = [...out.more, ...out.fewer];
  const most = Math.max(0, ...rows.map((r) => Math.abs(r.difference)));
  return (
    <>
      <p class="otl-note" role="status">
        {out.season} season, through week {out.throughWeek}. This can be a day or two behind.
      </p>
      {rows.length === 0 ? (
        <section class="ots-card">
          <p>
            Nobody has enough chances yet. A player needs {props.weeks === "4" ? "three" : "five"}{" "}
            games.
          </p>
        </section>
      ) : (
        <div class="ot-td-two">
          <Table
            id="ot-td-more"
            title="Scored more than his chances"
            side="more"
            rows={out.more}
            most={most}
            rosters={props.rosters}
          />
          <Table
            id="ot-td-fewer"
            title="Scored fewer"
            side="fewer"
            rows={out.fewer}
            most={most}
            rosters={props.rosters}
          />
        </div>
      )}
    </>
  );
}
