/** The server spells a player two ways: our key (`sleeper:9221`, on the board, the
 * advice and the picks) and the bare id inside it (`9221`, in the pick odds). This is
 * the one place that turns the first into the second, so every reader of the reports
 * matches players the same way. An id with another prefix (`espn:<id>`) is returned as
 * it is: its bare form could be another player's Sleeper id. */
export function bareId(id: string): string {
  return id.startsWith("sleeper:") ? id.slice("sleeper:".length) : id;
}
