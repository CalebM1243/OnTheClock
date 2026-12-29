/**
 * The player look-up of a finished league (issue #2500). The server's `/player`
 * answers nothing once the season is over, so the name is matched against the list site
 * search finds players in, and his view opens by his id. It shows nothing until a name is
 * asked for. The list's ids are Sleeper's: an ESPN league's view matches them on the server.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { nameFinder, words, type FoundName, type NameRow } from "../site/find-names";
import { onFindWish, takeFindWish } from "./find-wish";
import { LOAD_TIMEOUT_MS, request, UNEXPECTED, type LeagueFetch } from "./load";

interface Asking {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

type Looked =
  | { readonly kind: "looking" }
  | { readonly kind: "failed"; readonly message: string }
  | { readonly kind: "found"; readonly name: string; readonly players: readonly FoundName[] };

/** Those whose whole name it is, else all who fit. */
function meant(rows: readonly NameRow[], name: string): readonly FoundName[] {
  const found = nameFinder(rows)(name);
  const typed = words(name).join(" ");
  const exact = found.filter((one) => words(one.name).join(" ") === typed);
  return exact.length > 0 ? exact : found;
}

async function lookUp(asking: Asking, name: string): Promise<Looked> {
  const read = async (answer: {
    readonly status: number;
    readonly json: () => Promise<unknown>;
  }): Promise<Looked> => {
    const body = (await answer.json().catch(() => null)) as { players?: unknown } | null;
    if (answer.status !== 200 || !Array.isArray(body?.players))
      return { kind: "failed", message: UNEXPECTED };
    return { kind: "found", name, players: meant(body.players as NameRow[], name) };
  };
  const got = await request<Looked>(
    asking.fetch,
    asking.serverUrl,
    asking.token,
    "/api/v1/nfl/players/names",
    read,
    LOAD_TIMEOUT_MS,
  );
  if (got.kind === "problem" || got.kind === "stale")
    return { kind: "failed", message: got.message };
  return got.kind === "needs-key" ? { kind: "failed", message: UNEXPECTED } : got;
}

/** Takes the name asked for and looks it up; only the last one asked for is shown. */
function useLook(asking: Asking): Looked | null {
  const [looked, setLooked] = useState<Looked | null>(null);
  const asked = useRef(0);
  useEffect(() => {
    const take = (): void => {
      const name = takeFindWish();
      if (name === null) return;
      const count = (asked.current += 1);
      setLooked({ kind: "looking" });
      void lookUp(asking, name).then((got) => {
        if (asked.current === count) setLooked(got);
      });
    };
    take();
    return onFindWish(take);
  }, []);
  return looked;
}

function Players({ players }: { readonly players: readonly FoundName[] }): JSX.Element {
  // The picture is Sleeper's too, whatever site the page's league is on.
  return (
    <ul class="otl-rows">
      {players.map((one) => (
        <li key={one.playerId} class="ot-taps">
          <Tap
            pic={<PlayerPic source="sleeper" player={one} />}
            player={{
              bySleeperId: true,
              playerId: one.playerId,
              name: one.name,
              position: one.position,
              team: one.team,
              injury: null,
            }}
          />{" "}
          <span>
            {one.name}
            {one.team === null ? "" : ` · ${one.team}`}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function ClosedFind(props: Asking): JSX.Element | null {
  const looked = useLook(props);
  const card = useRef<HTMLElement>(null);
  const one = looked?.kind === "found" && looked.players.length === 1;
  useEffect(() => {
    if (one) card.current?.querySelector<HTMLElement>(".ot-tap")?.click();
  }, [looked]);
  if (looked === null) return null;
  return (
    <section ref={card} class="ots-card" aria-label="Look up a player">
      {looked.kind === "looking" && <p role="status">Looking…</p>}
      {looked.kind === "failed" && <p role="status">{looked.message}</p>}
      {looked.kind === "found" && (
        <>
          <p role="status">
            {looked.players.length === 0
              ? `No player by the name “${looked.name}”.`
              : one
                ? "1 player found."
                : `${looked.players.length} players fit. Tap yours.`}
          </p>
          <Players players={looked.players} />
        </>
      )}
    </section>
  );
}
