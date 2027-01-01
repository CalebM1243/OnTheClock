/** "Your call", fetched when a player's view is opened on the Board. */
import type { ComponentChildren, JSX } from "preact";
import { useMemo } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import type { Result } from "../board/load";
import { YourCalls } from "../player/your-call";
import { part } from "../site/later";
import type { CallServer } from "./load";
import type { YourCallProps } from "./YourCall";

const code = part(
  "your-call",
  () => Promise.all([import("./YourCall"), import("./styles")]),
  ([, styles]) => styles.YOUR_CALL_CSS,
);

function YourCallLater(props: YourCallProps): JSX.Element | null {
  const it = code.useIt("your call");
  if (it.here === null) return it.wait;
  const [{ YourCall }] = it.here;
  return <YourCall {...props} />;
}

/** Gives every player view under it a "Your call". */
export function CallsMade(props: {
  readonly board: Result<BoardOut> | null;
  readonly server: CallServer;
  readonly onSaved: () => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { board, server, onSaved } = props;
  const listed = board?.kind === "ok" ? board.value : null;
  const calling = useMemo(
    () => ({
      board: listed,
      part: ({ playerId }: { readonly playerId: string }) => (
        <YourCallLater
          key={playerId}
          playerId={playerId}
          players={listed?.players ?? []}
          server={server}
          onSaved={onSaved}
        />
      ),
    }),
    [listed, server.fetch, server.serverUrl, server.token, onSaved],
  );
  return <YourCalls.Provider value={calling}>{props.children}</YourCalls.Provider>;
}
