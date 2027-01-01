/**
 * Touchdown luck (issue #2208): who has scored more or fewer touchdowns than an average
 * player would have from the same spots. Something to read, not advice.
 */
import type { JSX } from "preact";
import { KeptLine, useLast } from "../site/use-kept";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { More } from "../league/More";
import { LeagueLine } from "../site/LeagueLine";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { askLuck, type Group, type TouchdownLuckOut, type Weeks } from "./load";
import { TouchdownsIntro } from "./Intro";
import { useMarks } from "./mine";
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
  const { fetch, serverUrl, storage } = props;
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "touchdowns",
    of: `${group}|${weeks}`,
    waiting,
    read: () => askLuck(fetch, serverUrl, token, group, weeks),
    again: [fetch, serverUrl, attempt],
  });
  return { result: loaded, kept, retry: (): void => setAttempt((n) => n + 1) };
}

/** Under the tables, once there is something over it. */
function Credit(): JSX.Element {
  return (
    <>
      <More label="What expected means">
        <p class="otl-note">
          Expected is what an average player scores from the same spots on the field. A gap often
          evens out. It doesn&apos;t say when, and our projections don&apos;t use it. Good players
          can beat the average for years.
        </p>
      </More>
      <p class="otl-note">
        Expected touchdowns by ffopportunity (ffverse), from nflverse play data, under CC BY-SA 4.0.
        These tables are shared under the same licence.
      </p>
      <p class="ot-td-credit">
        <a href="https://github.com/ffverse/ffopportunity">About ffopportunity</a>
        <a href="https://creativecommons.org/licenses/by-sa/4.0/">The licence</a>
      </p>
    </>
  );
}

export function TouchdownsApp(props: TouchdownsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [group, setGroup] = useState<Group>("all");
  const [weeks, setWeeks] = useState<Weeks>("season");
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  const { result, kept, retry } = useLuck(props, token, group, weeks, signedOut);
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
      <PageHeader
        page={null}
        back
        heading="Touchdown luck"
        help="touchdowns"
        line="Scored against chances."
      />
      <LeagueLine storage={props.storage} />
      <TouchdownsIntro group={group} weeks={weeks} onGroup={setGroup} onWeeks={setWeeks} />
      {result === null && <Loading shape="rows">Reading the season…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the touchdown numbers" message={result.message} onRetry={retry} />
      )}
      <KeptLine shown={kept} what="the touchdown numbers" onRetry={retry} />
      {result?.kind === "ok" && <Both of={props} token={token} out={result.value} weeks={weeks} />}
      {result !== null && <Credit />}
      <SiteFooter from="touchdowns" />
    </div>
  );
}

function Both(props: {
  readonly of: TouchdownsAppProps;
  readonly token: string;
  readonly out: TouchdownLuckOut;
  readonly weeks: Weeks;
}): JSX.Element {
  const { out } = props;
  const rows = [...out.more, ...out.fewer];
  const most = Math.max(0, ...rows.map((r) => Math.abs(r.difference)));
  const { fetch, serverUrl, storage } = props.of;
  const ids = rows.map((r) => r.playerId);
  const marks = useMarks(fetch, serverUrl, props.token, storage, ids);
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
            marks={marks}
          />
          <Table
            id="ot-td-fewer"
            title="Scored fewer"
            side="fewer"
            rows={out.fewer}
            most={most}
            marks={marks}
          />
        </div>
      )}
    </>
  );
}
