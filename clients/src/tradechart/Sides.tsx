/** Your trade: the two sides with their sums, and the check's answer right under them. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import type { FoundPlayer, TradeChartOut } from "../core/api.gen";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { Tap } from "../player/Tap";
import { ShareButton } from "../share/OpenShare";
import type { LeagueSetup } from "../site/league-setup";
import { Answer } from "../tradecheck/Answer";
import { MAX_SIDE, requestBody, verdict } from "../tradecheck/load";
import { Picker, type Finder } from "../tradecheck/Picker";
import { useAnswer, type Result } from "../tradecheck/use";
import { missingWords, total, weeksWords } from "./load";
import type { Side } from "./Rows";
import type { Trade } from "./trade";
import { useUneven } from "./use";

const MAX_TEAM = 25;

interface SidesProps {
  readonly trade: Trade;
  /** `null` while there is no chart: only the values are missing then. */
  readonly chart: TradeChartOut | null;
  readonly setup: LeagueSetup;
  readonly finder: Finder;
}

/** A player's chart value, or `null` when he isn't on it. */
const valueIn = (chart: TradeChartOut, id: string): number | null =>
  chart.players.find((p) => p.playerId === id)?.value ?? null;

function One(
  props: SidesProps & { readonly title: string; readonly side: Side; readonly label: string },
): JSX.Element {
  const { chart, trade } = props;
  const players = trade[props.side];
  const row = (p: FoundPlayer): JSX.Element => {
    const value = chart === null ? null : valueIn(chart, p.playerId);
    return (
      <>
        <PlayerCell
          source="sleeper"
          player={p}
          class="ottb-who ot-taps"
          pic={<Tap player={p} pic={<PlayerPic source="sleeper" player={p} />} />}
        />
        {chart !== null && (
          <span class="ottb-worth">
            {value === null ? <small>Not on the chart</small> : <strong>{value}</strong>}
          </span>
        )}
      </>
    );
  };
  const sum = chart === null ? null : total(players.map((p) => valueIn(chart, p.playerId)));
  return (
    <div class="ottb-pick">
      <Picker
        finder={props.finder}
        heading="h3"
        title={props.title}
        label={props.label}
        picked={players}
        most={MAX_SIDE}
        onChange={(next) => trade.set(props.side, next)}
        row={row}
        empty="Nobody yet."
      />
      {sum !== null && (
        <p class="ottb-sum" aria-live="polite">
          Total <strong>{sum.sum}</strong>
          {missingWords(sum.missing)}
        </p>
      )}
    </div>
  );
}

/** Two thirties are not a sixty when one side fills more spots: said with the check's
 * answer, until the button gives the whole answer. */
function Uneven(props: SidesProps & { readonly asked: boolean }): JSX.Element | null {
  const { give, get, team } = props.trade;
  const uneven =
    props.chart !== null && give.length > 0 && get.length > 0 && give.length !== get.length;
  const ids = (players: readonly FoundPlayer[]): string[] => players.map((p) => p.playerId);
  const body = requestBody(props.setup, ids(give), ids(get), ids(team));
  const answer = useUneven(props.finder, body, uneven);
  if (!uneven) return null;
  return (
    <div class="ottb-uneven">
      <p>Two times 30 isn't 60, because a roster spot is used. Don't go by the totals alone.</p>
      {answer !== null && !props.asked && (
        <p>
          <strong>The check says: {verdict(answer.change, answer.weeksCounted)}.</strong>
        </p>
      )}
    </div>
  );
}

function Actions(
  props: SidesProps & { readonly result: Result; readonly run: () => void },
): JSX.Element {
  const { chart, result } = props;
  const { give, get, clear } = props.trade;
  const ready = give.length > 0 && get.length > 0;
  const weighed = (players: readonly FoundPlayer[], of: TradeChartOut) =>
    players.map((p) => ({ name: p.name, playerId: p.playerId, value: valueIn(of, p.playerId) }));
  return (
    <>
      <div class="ottb-do">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={!ready}
          onClick={props.run}
        >
          {result.state === "working" ? "Working it out…" : "Check the trade"}
        </button>
        {chart !== null && (
          <ShareButton
            load={() => import("../share/TradeChartSheet").then((m) => m.TradeChartSheet)}
            sheet={{
              give: weighed(give, chart),
              get: weighed(get, chart),
              players: chart.players,
              weeks: weeksWords(chart.weeksCounted),
            }}
          />
        )}
        {give.length + get.length > 0 && (
          <button type="button" class="ot-btn" data-kind="quiet" onClick={clear}>
            Clear
          </button>
        )}
      </div>
      {!ready && <p class="otl-note">Add at least one player to each side.</p>}
    </>
  );
}

/** Both sides with their search boxes, the team, and the check. */
function Full(
  props: SidesProps & { readonly result: Result; readonly run: () => void },
): JSX.Element {
  const { team, set } = props.trade;
  const { result, run } = props;
  return (
    <>
      <div class="ottb-two">
        <One {...props} title="You give" side="give" label="Add a player you give" />
        <One {...props} title="You get" side="get" label="Add a player you get" />
      </div>
      <details class="ottc-team">
        <summary>Add your team for a better answer</summary>
        <Picker
          finder={props.finder}
          heading="h3"
          title="The rest of your team"
          label="Add a player you keep"
          picked={team}
          most={MAX_TEAM}
          onChange={(next) => set("team", next)}
        />
      </details>
      <Uneven {...props} asked={result.state !== "idle"} />
      <Actions {...props} result={result} run={run} />
      <div aria-live="polite">
        {result.state === "problem" && (
          <p class="otd-problem" role="alert">
            {result.message}
          </p>
        )}
        {result.state === "ok" && <Answer answer={result.answer} />}
      </div>
    </>
  );
}

/** Nobody chosen yet: a line for each side, so the values start near the top of a phone. */
function Nobody(props: { readonly onFind: () => void }): JSX.Element {
  return (
    <>
      <p class="ottb-nobody">
        <strong>You give:</strong> nobody yet
      </p>
      <p class="ottb-nobody">
        <strong>You get:</strong> nobody yet
      </p>
      <button type="button" class="ot-btn" onClick={props.onFind}>
        Find a player by name
      </button>
    </>
  );
}

export function Sides(props: SidesProps): JSX.Element {
  const { give, get, team } = props.trade;
  const [opened, setOpened] = useState(false);
  const someone = give.length + get.length + team.length > 0;
  // Once open it stays: taking the last player off mustn't take the boxes away.
  if (someone && !opened) setOpened(true);
  // Without a chart to tap, the search boxes are the only way in.
  const bare = !opened && !someone && props.chart !== null;
  const ids = (players: readonly FoundPlayer[]): string[] => players.map((p) => p.playerId);
  // "Find a player by name" gives way to the search boxes: the keyboard goes on in the first.
  const section = useRef<HTMLElement>(null);
  const asked = useRef(false);
  useLayoutEffect(() => {
    if (!asked.current || bare) return;
    asked.current = false;
    section.current?.querySelector("input")?.focus();
  }, [bare]);
  const find = (): void => {
    asked.current = true;
    setOpened(true);
  };
  const { result, run } = useAnswer(
    props.finder,
    requestBody(props.setup, ids(give), ids(get), ids(team)),
  );
  return (
    <section ref={section} class="ots-card" aria-labelledby="ottb-trade">
      <h2 id="ottb-trade">Your trade</h2>
      <p class="otl-note">Tap Give or Get beside a player below, or find him by name.</p>
      {bare ? <Nobody onFind={find} /> : <Full {...props} result={result} run={run} />}
    </section>
  );
}
