/**
 * The strategies page drawn at build time (`scripts/drawn-page-plugin.mjs`), from the same
 * file the server answers from: it reads without scripts, and the script takes the
 * drawing over without anything moving.
 */
import { renderToString } from "preact-render-to-string";

import file from "../../../backend/src/ontheclock/showcase/strategies.json";
import type { Strategies, Strategy } from "../core/api.gen";
import type { Drawing } from "../site/drawn";
import { StrategiesApp } from "./StrategiesApp";
import { PAGE_CSS } from "./page-css";

/** The file as the server answers it: what the file leaves out, filled in. */
export function fromFile(source: unknown): Strategies {
  const data = source as Strategies;
  return {
    ...data,
    strategies: data.strategies.map(
      (s: Partial<Strategy>) =>
        ({
          ...s,
          results: s.results ?? [],
          withOdds: s.withOdds ?? [],
          evidence: s.evidence ?? null,
        }) as Strategy,
    ),
  };
}

export function draw(): Drawing {
  const data = fromFile(file);
  const nothing = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };
  return {
    html: renderToString(
      <StrategiesApp
        drawn={data}
        serverUrl=""
        storage={nothing}
        fetch={() => Promise.reject(new Error("not while building"))}
      />,
    ),
    css: PAGE_CSS,
    data,
  };
}
