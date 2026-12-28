/** Under your own result: whom the other teams will probably keep, asked for with a tap,
 * and the best players who come back into the draft. Sleeper leagues only. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { BackPlayer, EveryoneOut, KeptPlayer, TeamGuess } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueSetup } from "../site/league-setup";
import { Tap } from "../player/Tap";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { NumberField } from "./fields";
import { knownLeague, onEspn, type KnownLeague } from "./known-league";
import { DEFAULT_EXTRAS, loadEveryone, type Failure, type KeepersFetch } from "./load";

export interface OthersProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  readonly token: string;
  readonly setup: LeagueSetup;
  /** The most keepers set on the page. */
  readonly maxKeepers: number;
  /** How many rounds earlier the person's last read said keepers cost. */
  readonly earlier: number;
  readonly onKeyProblem: (failure: Failure | null) => void;
}

const HEADING = "What the others will probably keep";

export function Others(props: OthersProps): JSX.Element | null {
  const { storage, setup } = props;
  const league = knownLeague(storage, setup);
  if (league?.site === "sleeper") return <Guesses {...props} league={league} />;
  if (league === null && !onEspn(storage, setup)) return null;
  return (
    <section class="ots-card" aria-labelledby="otk-others">
      <h2 id="otk-others">{HEADING}</h2>
      <p>Sleeper leagues only for now.</p>
    </section>
  );
}

type Result =
  | { readonly state: "idle" | "working" }
  | { readonly state: "ok"; readonly out: EveryoneOut }
  | { readonly state: "problem"; readonly message: string };

/** One ask at a time, and an answer only shows for the question it was asked for. */
function useEveryone(props: OthersProps & { readonly league: KnownLeague }, most: number | null) {
  const { serverUrl, fetch, token, league, earlier } = props;
  const question = JSON.stringify([league.id, league.user, earlier, most]);
  const [asked, setAsked] = useState<{ readonly question: string; readonly result: Result }>();
  const latest = useRef(0);
  const run = (): void => {
    const mine = ++latest.current;
    const setResult = (result: Result): void => setAsked({ question, result });
    setResult({ state: "working" });
    void loadEveryone(fetch, serverUrl, token, league.id, league.user, earlier, most).then(
      (loaded) => {
        if (mine !== latest.current) return;
        if (loaded.kind === "ok") setResult({ state: "ok", out: loaded.value });
        else if (loaded.kind === "problem") {
          setResult({ state: "problem", message: loaded.message });
        } else {
          props.onKeyProblem(loaded);
          setResult({ state: "idle" });
        }
      },
    );
  };
  const result: Result = asked?.question === question ? asked.result : { state: "idle" };
  return { result, run };
}

function Guesses(props: OthersProps & { readonly league: KnownLeague }): JSX.Element {
  // Set where the league doesn't say how many may be kept.
  const [answered, setAnswered] = useState<number | null>(null);
  const own = props.maxKeepers === DEFAULT_EXTRAS.maxKeepers ? null : props.maxKeepers;
  const { result, run } = useEveryone(props, answered ?? own);
  const out = result.state === "ok" ? result.out : null;
  return (
    <section class="ots-card" aria-labelledby="otk-others" aria-live="polite">
      <h2 id="otk-others">{HEADING}</h2>
      <p>Our best guess: the players who gain most. People keep their favorites.</p>
      <button type="button" class="ot-btn" disabled={result.state === "working"} onClick={run}>
        {result.state === "working" ? "Working it out…" : "Show the other teams"}
      </button>
      {result.state === "problem" && (
        <p class="otd-problem" role="alert">
          {result.message}
        </p>
      )}
      {out !== null && out.maxKeepers === null && !out.final && (
        <div class="otk-grid">
          <NumberField
            label="Your league doesn't say how many each team may keep. How many?"
            value={0}
            min={1}
            max={6}
            onChange={setAnswered}
          />
        </div>
      )}
      {out !== null && out.teams.length > 0 && <Answer out={out} />}
    </section>
  );
}

/** The rule every team's costs were worked out by. */
export function ruleLine(out: EveryoneOut): string {
  if (out.final) return "The draft has started, so these are the keepers named on Sleeper.";
  const auction = out.draftType === "auction";
  const early = out.roundsEarlier;
  const cost = auction
    ? "last season's price"
    : early > 0
      ? `last season's round, ${early} ${early === 1 ? "round" : "rounds"} earlier`
      : "last season's round";
  return (
    `Up to ${out.maxKeepers} a team, each at ${cost}, the same rule for all. ` +
    "Yearly raises and limits on how long a player may be kept aren't counted."
  );
}

function Answer({ out }: { readonly out: EveryoneOut }): JSX.Element {
  return (
    <>
      <p class="otk-hint otk-rule">{ruleLine(out)}</p>
      {out.teams
        .filter((team) => !team.mine)
        .map((team, n) => (
          <Team key={n} team={team} final={out.final} />
        ))}
      <h3>Back in the draft</h3>
      <p class="otk-hint">The best players on no team's list above, with their usual pick.</p>
      <ul class="otk-others" aria-label="Back in the draft">
        {out.back.map((p) => (
          <Line key={p.playerId} player={p} said={`Pick ${p.pick}`} />
        ))}
      </ul>
    </>
  );
}

function Team(props: { readonly team: TeamGuess; readonly final: boolean }): JSX.Element {
  const { team, final } = props;
  return (
    <>
      <h3>{team.name}</h3>
      {team.keepers.length === 0 ? (
        <p class="otk-hint">
          {final ? "No keeper named." : "Likely nobody: we see no player worth their cost."}
        </p>
      ) : (
        <ul class="otk-others">
          {team.keepers.map((p) => (
            <Line key={p.playerId} player={p} said={saidOf(p)} />
          ))}
        </ul>
      )}
    </>
  );
}

/** "Likely · round 9", or "Named on Sleeper". */
export function saidOf(p: KeptPlayer): string {
  const how = p.named ? "Named on Sleeper" : p.likely === "likely" ? "Likely" : "Maybe";
  const cost = p.round !== null ? `round ${p.round}` : p.price !== null ? `$${p.price}` : "";
  return cost === "" ? how : `${how} · ${cost}`;
}

function Line(props: {
  readonly player: KeptPlayer | BackPlayer;
  readonly said: string;
}): JSX.Element {
  const p = props.player;
  const player = {
    playerId: p.playerId,
    name: p.name ?? "A player we don't rate",
    position: p.position,
    team: p.team,
  };
  return (
    <li class="ot-taps">
      <PlayerCell
        source="sleeper"
        player={player}
        size="s"
        pic={<Tap player={player} pic={<PlayerPic source="sleeper" player={player} size="s" />} />}
      />
      <span class="otk-others-said">{props.said}</span>
    </li>
  );
}
