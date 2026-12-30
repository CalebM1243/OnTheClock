/**
 * "Who usually goes around your pick" on the page before the draft: a tab for each of the
 * person's picks in the first eight rounds, and in each the players who should still be
 * there and the last ones probably gone. With no spot (no order yet, an auction, a rookie
 * draft) it is one list.
 */
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { ordinal } from "../core/format";
import { noteId, starred, withTag } from "../core/my-list";
import { tabKey } from "../core/tab-key";
import { fetchTags, tagOf, tagsById, type PlayerTag } from "../core/tags";
import { WEB_TAG_WORDS } from "../core/web-tags";
import { browserStore } from "../site/browser-store";
import { Icon } from "../site/Icon";
import { likely, PricesContext, usePrices } from "../site/use-prices";
import { Tap, TapName, type TapPlayer } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import {
  aroundPick,
  justBefore,
  loadAroundPick,
  myPicks,
  SHOWN,
  type AroundList,
  type DraftDay,
  type DraftDayAsk,
  type MyPick,
} from "./draft-day";
import { useViewFacts, type ViewFacts } from "./around-facts";

export type AroundPickProps = Pick<DraftDayAsk, "fetch" | "serverUrl" | "token"> & {
  readonly day: DraftDay;
};

type Tags = ReadonlyMap<string, PlayerTag>;

/** What a tapped player's view shows: the Board's facts, once their script is in. */
const FactsContext = createContext<ViewFacts | null>(null);

/** The person's marks from the Board (none when they can't be read), and a way to note one
 * pressed in a player's view, so his row says it at once. */
function useMarks({ fetch, serverUrl, token }: AroundPickProps) {
  const [marks, setMarks] = useState<Tags>(new Map());
  useEffect(() => {
    let live = true;
    void fetchTags(fetch, serverUrl, token).then((read) => {
      if (live && read !== null) setMarks(tagsById(read));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  const mark = (playerId: string, on: boolean): void => {
    const id = noteId(playerId) ?? playerId;
    setMarks((was) => withTag(was, starred(was, id, on)));
  };
  return { marks, mark };
}

/** Picture and name, either of which opens him. His id is Sleeper's even in an ESPN
 * league. `PlayerCell`'s look, with the name as a tap. */
function Player({ player }: { readonly player: BoardPlayer }): JSX.Element {
  const facts = useContext(FactsContext);
  const tapped: TapPlayer = facts?.(player) ?? { ...player, injury: null, bySleeperId: true };
  return (
    <span class="op-cell">
      <Tap player={tapped} pic={<PlayerPic source="sleeper" player={player} />} />
      <span class="op-words">
        <span class="op-name">
          <TapName player={tapped} beside />
        </span>
        <span class="op-meta">
          {player.position !== null && (
            <span class="op-pos" data-pos={player.position}>
              {player.position}
            </span>
          )}
          {player.team !== null && <span>{player.team}</span>}
        </span>
      </span>
    </span>
  );
}

function Rows(props: {
  readonly players: readonly BoardPlayer[];
  readonly usual: boolean;
  readonly marks: Tags;
}): JSX.Element {
  const prices = useContext(PricesContext);
  return (
    <ul>
      {props.players.map((player) => {
        const tag = tagOf(props.marks, player.playerId)?.tag;
        return (
          <li key={player.playerId} class="ot-taps">
            <Player player={player} />
            {tag === undefined || tag === null ? null : (
              <span class="otl-tagged">{WEB_TAG_WORDS[tag]}</span>
            )}
            {likely(prices, player.playerId) === null ? null : (
              <span class="otl-usual">
                <span class="otl-sr">likely price </span>
                {likely(prices, player.playerId)}
              </span>
            )}
            {!props.usual || player.adp === null ? null : (
              <span class="otl-usual">
                <span class="otl-sr">usual pick </span>
                {Math.max(1, Math.round(player.adp))}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Panel(props: {
  readonly board: BoardOut;
  readonly pick: number;
  readonly marks: Tags;
}): JSX.Element {
  const gone = justBefore(props.board, props.pick);
  const still = aroundPick(props.board, props.pick);
  return (
    <>
      <h3>Should still be there</h3>
      <Rows players={still} usual marks={props.marks} />
      {gone.length === 0 ? null : (
        <>
          <h3>Probably gone just before</h3>
          <Rows players={gone} usual marks={props.marks} />
        </>
      )}
    </>
  );
}

function Rounds(props: {
  readonly board: BoardOut;
  readonly picks: readonly MyPick[];
  readonly marks: Tags;
}): JSX.Element {
  const { picks } = props;
  const [open, setOpen] = useState(0);
  const at = Math.min(open, picks.length - 1);
  const onKeyDown = (event: KeyboardEvent): void => {
    const to = tabKey(event.key, at, picks.length);
    if (to === null) return;
    event.preventDefault();
    setOpen(to);
    const list = event.currentTarget as HTMLElement;
    list.querySelectorAll<HTMLElement>("button")[to]?.focus();
  };
  const sizes = picks.map((one) => [
    justBefore(props.board, one.pick).length,
    aroundPick(props.board, one.pick).length,
  ]);
  const short = [0, 1].some(
    (list) => (sizes[at]?.[list] ?? 0) < Math.max(...sizes.map((size) => size[list] ?? 0)),
  );
  return (
    <>
      <div class="ot-seg otl-rounds" role="tablist" aria-label="Your picks" onKeyDown={onKeyDown}>
        {picks.map((one, i) => (
          <button
            key={one.pick}
            type="button"
            role="tab"
            id={`otl-pick-${String(one.pick)}`}
            aria-selected={i === at}
            aria-controls={`otl-panel-${String(one.pick)}`}
            tabIndex={i === at ? 0 : -1}
            onClick={() => setOpen(i)}
          >
            {ordinal(one.round)}: {one.pick}
          </button>
        ))}
      </div>
      {/* All in one place, so lists of one length never make the page jump; where a longer
          one would leave room under the open one, the card fits the open one. */}
      <div class="otl-panels" data-fit={short ? "" : undefined}>
        {picks.map((one, i) => (
          <div
            key={one.pick}
            role="tabpanel"
            id={`otl-panel-${String(one.pick)}`}
            aria-labelledby={`otl-pick-${String(one.pick)}`}
            data-off={i === at ? undefined : ""}
          >
            <Panel board={props.board} pick={one.pick} marks={props.marks} />
          </div>
        ))}
      </div>
    </>
  );
}

/** What the numbers can't know. */
function Cautions({ day }: { readonly day: DraftDay }): JSX.Element {
  const keeps = day.setup.formatName === "keeper" || day.setup.formatName === "dynasty";
  return (
    <>
      {keeps && (
        <p class="otl-note">
          Your league keeps players, so a usual pick here comes earlier than it sounds.
        </p>
      )}
      {day.myPicks === undefined && (
        <p class="otl-note">These pick numbers don't count traded picks.</p>
      )}
    </>
  );
}

function heading(day: DraftDay): string {
  if (day.setup.auction) return "The top players in your scoring";
  return day.setup.slot === 0 ? "Who usually goes first" : "Who usually goes around your pick";
}

function Body(props: {
  readonly day: DraftDay;
  readonly list: AroundList | null;
  readonly marks: Tags;
}): JSX.Element {
  const { day, list, marks } = props;
  if (list === null)
    return (
      <span class="ots-skel" aria-hidden="true">
        {Array.from({ length: SHOWN }, (_, i) => (
          <i key={i} />
        ))}
      </span>
    );
  const picks = myPicks(day);
  if (list.board === null || picks.length === 0)
    return <Rows players={list.players} usual={!day.setup.auction} marks={marks} />;
  return (
    <>
      <Cautions day={day} />
      <Rounds board={list.board} picks={picks} marks={marks} />
    </>
  );
}

/** The players who usually go around the person's picks (who goes first while no order is
 * set; the league's best in an auction). */
export function AroundPickCard(props: AroundPickProps): JSX.Element | null {
  const { day, fetch, serverUrl, token } = props;
  const [list, setList] = useState<AroundList | null>(null);
  const { marks, mark } = useMarks(props);
  const prices = usePrices({ fetch, serverUrl, token }, browserStore(), day.setup);
  useEffect(() => {
    let live = true;
    void loadAroundPick({ fetch, serverUrl, token }, day.setup).then((found) => {
      if (live) setList(found);
    });
    return () => {
      live = false;
    };
  }, [day, fetch, serverUrl, token]);
  const facts = useViewFacts(props, list?.board ?? null, mark);
  const players = list?.players ?? null;
  if (players !== null && players.length === 0) return null;
  const { auction } = day.setup;
  return (
    <section class="ots-card otl-around" aria-labelledby="otl-around-title">
      <div class="otl-around-head">
        <h2 id="otl-around-title">{heading(day)}</h2>
        {!auction && <span aria-hidden="true">Usual pick</span>}
        {prices?.prices && <span aria-hidden="true">Likely price</span>}
      </div>
      {list?.standIn && <p class="otl-note">{list.standIn}</p>}
      <PricesContext.Provider value={prices}>
        <FactsContext.Provider value={facts}>
          <Body day={day} list={list} marks={marks} />
        </FactsContext.Provider>
      </PricesContext.Provider>
      <a class="otl-around-all" href="/app/board/">
        See every player, ranked for your league
        <Icon name="chevron-right" />
      </a>
    </section>
  );
}
