/** Under your own result: whom the other teams will probably keep, asked for with a tap,
 * and the best players who come back into the draft. Sleeper and ESPN leagues. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { BackPlayer, EveryoneOut, KeptPlayer, TeamGuess } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueSetup } from "../site/league-setup";
import { PicksCredit } from "../site/PicksCredit";
import { Tap } from "../player/Tap";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { espnId } from "./EspnFill";
import { NumberField } from "./fields";
import { knownLeague } from "./known-league";
import { type Failure, type KeepersFetch } from "./ask";
import { DEFAULT_EXTRAS, loadEspnEveryone, loadEveryone } from "./load";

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

type Site = "Sleeper" | "ESPN";

/** The league asked about. ESPN needs no username. */
interface Asked {
  readonly site: Site;
  readonly id: string;
  readonly user: string;
}

export function Others(props: OthersProps): JSX.Element | null {
  const { storage, setup } = props;
  const league = knownLeague(storage, setup);
  if (league?.site === "sleeper") {
    return <Guesses {...props} league={{ ...league, site: "Sleeper" }} />;
  }
  const espn = espnId(storage, setup);
  if (espn !== null) return <Guesses {...props} league={{ site: "ESPN", id: espn, user: "" }} />;
  if (league === null) return null;
  return (
    <section class="ots-card" aria-labelledby="otk-others">
      <h2 id="otk-others">{HEADING}</h2>
      <p>Sleeper and ESPN leagues only for now.</p>
    </section>
  );
}

type Result =
  | { readonly state: "idle" | "working" }
  | { readonly state: "ok"; readonly out: EveryoneOut }
  | { readonly state: "problem"; readonly message: string };

/** One ask at a time, and an answer only shows for the question it was asked for. */
function useEveryone(props: OthersProps & { readonly league: Asked }, most: number | null) {
  const { serverUrl, fetch, token, league, earlier } = props;
  const question = JSON.stringify([league.site, league.id, league.user, earlier, most]);
  const [asked, setAsked] = useState<{ readonly question: string; readonly result: Result }>();
  const latest = useRef(0);
  const run = (): void => {
    const mine = ++latest.current;
    const setResult = (result: Result): void => setAsked({ question, result });
    setResult({ state: "working" });
    const loading =
      league.site === "ESPN"
        ? loadEspnEveryone(fetch, serverUrl, token, league.id, earlier, most)
        : loadEveryone(fetch, serverUrl, token, league.id, league.user, earlier, most);
    void loading.then((loaded) => {
      if (mine !== latest.current) return;
      if (loaded.kind === "ok") setResult({ state: "ok", out: loaded.value });
      else if (loaded.kind === "problem") {
        setResult({ state: "problem", message: loaded.message });
      } else {
        props.onKeyProblem(loaded);
        setResult({ state: "idle" });
      }
    });
  };
  const result: Result = asked?.question === question ? asked.result : { state: "idle" };
  return { result, run };
}

function Guesses(props: OthersProps & { readonly league: Asked }): JSX.Element {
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
      {out !== null && out.teams.length > 0 && <Answer out={out} site={props.league.site} />}
    </section>
  );
}

/** The rule every team's costs were worked out by. */
export function ruleLine(out: EveryoneOut, site: Site = "Sleeper"): string {
  if (out.final) return `The draft has started, so these are the keepers named on ${site}.`;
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

/** For ESPN: which draft the costs are from, and whom we couldn't match. */
function EspnNotes({ out }: { readonly out: EveryoneOut }): JSX.Element {
  const left = out.unmatched ?? 0;
  return (
    <p class="otk-hint">
      Costs are from the {out.costSeason} draft. A player picked up after it has no cost and isn't
      guessed.
      {left > 0 &&
        ` ${left} ${left === 1 ? "player" : "players"} we couldn't match ${left === 1 ? "is" : "are"} left out.`}
    </p>
  );
}

function Answer({ out, site }: { readonly out: EveryoneOut; readonly site: Site }): JSX.Element {
  return (
    <>
      <p class="otk-hint otk-rule">{ruleLine(out, site)}</p>
      {site === "ESPN" && <EspnNotes out={out} />}
      {out.teams
        .filter((team) => !team.mine)
        .map((team, n) => (
          <Team key={n} team={team} final={out.final} site={site} />
        ))}
      <h3>Back in the draft</h3>
      <p class="otk-hint">The best players on no team's list above, with their usual pick.</p>
      <ul class="otk-others" aria-label="Back in the draft">
        {out.back.map((p) => (
          <Line key={p.playerId} player={p} said={`Pick ${p.pick > 0 ? p.pick : "–"}`} />
        ))}
      </ul>
      <PicksCredit from={out.picksFrom} class="otk-hint" />
    </>
  );
}

function Team(props: {
  readonly team: TeamGuess;
  readonly final: boolean;
  readonly site: Site;
}): JSX.Element {
  const { team, final, site } = props;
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
            <Line key={p.playerId} player={p} said={saidOf(p, site)} />
          ))}
        </ul>
      )}
    </>
  );
}

/** "Likely · round 9", or "Named on Sleeper". */
export function saidOf(p: KeptPlayer, site: Site = "Sleeper"): string {
  const how = p.named ? `Named on ${site}` : p.likely === "likely" ? "Likely" : "Maybe";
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
