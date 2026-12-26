/** What the relay (ESPN's, parameterised) needs to serve Yahoo's draft rooms. */
import { MAX_LINE_CHARS, isUrgent } from "../core/yahoo";
import type { RelayPlatform } from "./espn-relay";

export const YAHOO_PORT_NAME = "ontheclock-yahoo-capture";

export const YAHOO_PLATFORM: RelayPlatform = {
  label: "Yahoo",
  feedsPath: "/api/v1/yahoo/feeds",
  feedId: /^yahoo-[0-9a-f]{32}$/,
  isUrgent,
  maxLineChars: MAX_LINE_CHARS,
  leagueId: /^\d{1,12}$/,
};
