/**
 * "Compare ways to start" (#3230): the person's draft played on from a back, a receiver, a
 * tight end, a quarterback, or a player they name, all from their own spot. A row is one
 * start: how its finished team compares, and the six picks. Opened, it says who and how often.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { boardFormat, type LeagueSetup } from "../site/league-setup";
import { loadBoard } from "../board/load";
import { Search } from "../board/plan/Search";
import type { BoardPlayer, OpeningOut, OpeningsOut, OpeningTurn } from "../core/api.gen";
import { Tap } from "../player/Tap";
import type { Client } from "../practice/load";
import { Icon } from "../site/Icon";
import { PlayerPic } from "../ui/PlayerPic";
import { LeftOut, tapped, UsePlan, Waiting, when, type PlanFor } from "./first-parts";
import type { Asked } from "./first-rounds";
import {
  askStarts,
  FIRST_PICK,
  opened,
  planOf,
  questionKey,
  share,
  titled,
  verdict,
  type Named,
  type Question,
} from "./starts";
import { usePlayOf } from "./use-play";

const never = (): boolean => false;

/** The comparison on screen, and the ones already in hand, so that a step back is at once. */
export function useStarts(client: Client, asked: Asked) {
  const play = usePlayOf<OpeningsOut>(client, asked, never);
  const [question, setQuestion] = useState<Question>(FIRST_PICK);
  const seen = useRef(new Map<string, OpeningsOut>());
  const { phase } = play;
  if (phase.kind === "done") seen.current.set(questionKey(question), phase.played);
  const ask = (next: Question): void => {
    setQuestion(next);
    const known = seen.current.get(questionKey(next));
    if (known === undefined) play.start((at, settings) => askStarts(at, settings, next));
    else play.show(known);
  };
  const clear = (): void => {
    play.stop(false);
    seen.current.clear();
    setQuestion(FIRST_PICK);
  };
  return { phase, question, ask, stop: () => play.stop(false), clear };
}

type Ways = ReturnType<typeof useStarts>;

const pic = (player: OpeningTurn["players"][number], size: "s" | "m" = "m") => (
  <PlayerPic source="sleeper" player={{ ...player, team: player.nflTeam }} size={size} />
);

/** Six faces with their positions: how this start tends to go. */
function Strip({ turns }: { readonly turns: readonly OpeningTurn[] }): JSX.Element {
  return (
    <span class="otl-way-strip">
      {turns.map((turn) => (
        <span key={turn.pickNo}>
          {turn.players[0] === undefined ? null : pic(turn.players[0], "s")}
          <span class="op-pos" data-pos={turn.position}>
            {turn.position}
          </span>{" "}
        </span>
      ))}
    </span>
  );
}

function Turn({ turn }: { readonly turn: OpeningTurn }): JSX.Element | null {
  const [first, ...others] = turn.players;
  if (first === undefined) return null;
  return (
    <li class="ot-taps">
      <Tap player={tapped(first)} pic={pic(first)} />
      <span class="otl-way-who">
        <span class="otl-first-times">
          Round {turn.round}: {turn.position} in {share(turn.times, turn.of)}
        </span>
        <strong>
          {first.name} {share(first.times, turn.of)}
        </strong>
        {others.length === 0 ? null : (
          <span class="otl-first-times">
            or {others.map((p) => `${p.name} ${share(p.times, turn.of)}`).join(", ")}
          </span>
        )}
      </span>
    </li>
  );
}

function Way(props: {
  readonly start: OpeningOut;
  readonly ways: Ways;
  readonly answer: OpeningsOut;
  readonly plan: PlanFor;
}): JSX.Element {
  const { start, ways, answer, plan } = props;
  const [open, setOpen] = useState(false);
  const { question } = ways;
  const title =
    question.after === null
      ? titled(start.opening, question.player)
      : `Then ${opened(start.opening, null)}`;
  if (start.behind === null)
    return (
      <li class="otl-way">
        <p class="otl-way-head">
          <strong>{title}</strong> <span>{verdict(start, answer.starts)}</span>
        </p>
        <p class="otl-note">
          {start.opening === "player"
            ? `He was taken before your pick in all ${String(answer.total)} drafts.`
            : `None was left at your pick in any of the ${String(answer.total)} drafts.`}
        </p>
      </li>
    );
  return (
    <li class="otl-way">
      <button
        type="button"
        class="otl-way-open"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span class="otl-way-head">
          <strong>{title}</strong> <span>{verdict(start, answer.starts)}</span>
          <Icon name="chevron-down" />
        </span>
        <Strip turns={start.turns} />
      </button>
      {open && (
        <div class="otl-way-more">
          {start.there < answer.total && (
            <p class="otl-note">
              Still there in {start.there} of {answer.total} drafts, and compared in those.
            </p>
          )}
          <ul>
            {start.turns.map((turn) => (
              <Turn key={turn.pickNo} turn={turn} />
            ))}
          </ul>
          {question.after === null && (
            <button
              type="button"
              class="ot-btn"
              onClick={() => ways.ask({ ...question, after: start.opening })}
            >
              Compare the second pick
            </button>
          )}
          <UsePlan plan={plan} found={() => planOf(start)} />
        </div>
      )}
    </li>
  );
}

/** One more start: a player by name, from the Board's list for this league. */
function NameOne(props: {
  readonly client: Client;
  readonly setup: LeagueSetup;
  readonly onName: (player: Named) => void;
}): JSX.Element {
  const [players, setPlayers] = useState<readonly BoardPlayer[] | null>(null);
  const [said, setSaid] = useState("");
  const { client } = props;
  const load = async (): Promise<void> => {
    setSaid("Getting the players…");
    const board = await loadBoard(
      client.fetch,
      client.baseUrl,
      client.token,
      boardFormat(props.setup),
    );
    if (board.kind !== "ok") return void setSaid("We couldn't get the players. Try again.");
    setSaid("");
    setPlayers(board.value.players);
  };
  if (players === null)
    return (
      <>
        <button type="button" class="ot-btn" onClick={() => void load()}>
          Add a player to compare
        </button>
        <p role="status" class="otl-note otl-way-said">
          {said}
        </p>
      </>
    );
  return (
    <Search
      players={players}
      held={[]}
      title="the comparison"
      onAdd={(p) => {
        setPlayers(null);
        props.onName({ id: p.playerId.split(":").at(-1) ?? "", name: p.name });
      }}
    />
  );
}

function Compared(props: {
  readonly ways: Ways;
  readonly answer: OpeningsOut;
  readonly plan: PlanFor;
}): JSX.Element {
  const { ways, answer, plan } = props;
  const { player, after } = ways.question;
  const none = after !== null && answer.starts.every((start) => start.behind === null);
  return (
    <>
      {none ? (
        <p>{opened(after, player)} was gone by your first pick in every draft.</p>
      ) : (
        <ul class="otl-ways">
          {answer.starts.map((start) => (
            <Way
              key={`${after ?? ""}${start.opening}`}
              start={start}
              ways={ways}
              answer={answer}
              plan={plan}
            />
          ))}
        </ul>
      )}
      <p class="otl-note">
        Points are the whole team's over a season, against the best start here. They come from
        projections played out in {answer.total * answer.tries} drafts
        {answer.playedAt === null ? "" : ` on ${when(answer.playedAt)}`}, not from results. Your
        leaguemates will differ.
      </p>
      <LeftOut notes={answer.leftOut} />
    </>
  );
}

export function WaysToStart(props: {
  readonly ways: Ways;
  readonly plan: PlanFor;
  readonly setup: LeagueSetup;
}): JSX.Element {
  const { ways, plan, setup } = props;
  const { phase, question } = ways;
  const { after, player } = question;
  const resting = phase.kind !== "working";
  return (
    <>
      {after === null ? (
        phase.kind === "idle" && (
          <p>
            Open with a back, a receiver, a tight end or a quarterback? We finish your draft many
            times from each and compare the teams.
          </p>
        )
      ) : (
        <div class="otl-way-after">
          <h3>Your second pick, after {opened(after, player)}</h3>
          <button type="button" class="ot-btn" onClick={() => ways.ask({ player, after: null })}>
            Back to the first pick
          </button>
        </div>
      )}
      {phase.kind === "working" && (
        <Waiting
          what="Comparing"
          done={phase.done}
          total={phase.total}
          note="This takes under a minute, and waits while a live draft is on."
          onStop={ways.stop}
        />
      )}
      {phase.kind === "failed" && <p role="alert">{phase.message}</p>}
      {phase.kind === "done" && <Compared ways={ways} answer={phase.played} plan={plan} />}
      {(phase.kind === "idle" || phase.kind === "failed") && (
        <button
          type="button"
          class="ot-btn"
          disabled={plan.asked.spot === 0}
          onClick={() => ways.ask(question)}
        >
          {phase.kind === "failed" ? "Try again" : "Compare"}
        </button>
      )}
      {resting && after === null && plan.asked.spot > 0 && (
        <NameOne
          client={plan.client}
          setup={setup}
          onName={(named) => ways.ask({ player: named, after: null })}
        />
      )}
    </>
  );
}
