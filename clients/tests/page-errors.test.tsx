/** A page that breaks says so and tells the owner, without saying anything about the
 * person (#1345). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  forgetReported,
  noteShared,
  ownPlaces,
  readPageError,
  reportCrash,
  setOutbox,
  watchStrays,
  type Outbox,
  type PageError,
} from "../src/core/reports";
import { DAY_KEY, underDayLimit, webOutbox } from "../src/core/web-outbox";
import { readToWorker } from "../src/extension/protocol";
import { tellServer, type TellDeps } from "../src/extension/tell-server";
import { brokenTitle, Guard } from "../src/site/Guard";
import { PanelGuard } from "../src/ui/PanelGuard";

const BASE = "https://app.test/app/";
const sent: PageError[] = [];
const outbox: Outbox = {
  base: BASE,
  page: () => "league",
  pageError: (report) => sent.push(report),
  shared: () => undefined,
};

beforeEach(() => {
  sent.length = 0;
  forgetReported();
  setOutbox(outbox);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  setOutbox(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** A name and a league number, as a real message can hold. */
function secretError(): TypeError {
  const error = new TypeError("Pat Smith of league 123456789 has no roster");
  error.stack = [
    `TypeError: Pat Smith of league 123456789 has no roster`,
    `    at Row (${BASE}assets/league-Ab1.js:3:4567)`,
    `    at x (https://elsewhere.test/Pat.js:1:2)`,
    `    at y (${BASE}assets/vendor-Cd2.js:1:9)`,
    `    at z (${BASE}assets/third.js:2:2)`,
  ].join("\n");
  return error;
}

function Breaks(): never {
  throw secretError();
}

describe("the report", () => {
  it("holds the type, our first two places and no message, name or number", () => {
    reportCrash(secretError(), "league-lineup");
    expect(sent).toEqual([
      {
        page: "league-lineup",
        type: "TypeError",
        places: ["league-Ab1.js:3:4567", "vendor-Cd2.js:1:9"],
        device: "computer",
      },
    ]);
    expect(JSON.stringify(sent)).not.toMatch(/Pat|123456789|roster|app\.test/);
  });

  it("is sent once a page view", () => {
    reportCrash(secretError(), "league");
    reportCrash(secretError(), "league");
    expect(sent).toHaveLength(1);
  });

  it("reads Firefox and Safari stacks, and skips queries", () => {
    expect(ownPlaces(`f@${BASE}assets/a.js?v=2:10:20\n`, BASE)).toEqual(["a.js:10:20"]);
  });

  it("names an unknown error type 'other'", () => {
    const error = new Error("x");
    error.name = "PatSmithError";
    reportCrash(error, "league");
    expect(sent[0]?.type).toBe("other");
  });

  it("counts a stray error only when it is from our own scripts", () => {
    const stop = watchStrays(window);
    const theirs = new Error("an extension");
    theirs.stack = "at a (chrome-extension://other/x.js:1:1)";
    window.dispatchEvent(new ErrorEvent("error", { error: theirs }));
    window.dispatchEvent(new ErrorEvent("error", { error: "Script error." }));
    expect(sent).toHaveLength(0);
    window.dispatchEvent(new ErrorEvent("error", { error: secretError() }));
    expect(sent).toHaveLength(1);
    stop();
  });

  it("leaves out a fade that the next page doesn't take part in", () => {
    const stop = watchStrays(window);
    const reject = (message: string): void => {
      const reason = Object.assign(secretError(), { message });
      window.dispatchEvent(Object.assign(new Event("unhandledrejection"), { reason }));
    };
    reject("Transition was aborted because of invalid state. ViewTransition opt-in disabled");
    expect(sent).toHaveLength(0);
    reject("something of ours");
    expect(sent).toHaveLength(1);
    stop();
  });

  it("never throws, whatever the outbox does", () => {
    setOutbox({
      ...outbox,
      pageError: () => {
        throw new Error("no");
      },
      shared: () => {
        throw new Error("no");
      },
    });
    expect(() => reportCrash(secretError(), "league")).not.toThrow();
    expect(() => noteShared("rivalry", "save")).not.toThrow();
  });
});

describe("the web page's sending", () => {
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
  beforeEach(() => kept.clear());

  it("stops at five a day", () => {
    const answers = Array.from({ length: 7 }, () => underDayLimit(storage, "Mon"));
    expect(answers.filter(Boolean)).toHaveLength(5);
    expect(underDayLimit(storage, "Tue")).toBe(true);
    expect(kept.get(DAY_KEY)).toBe("Tue 1");
  });

  it("posts and forgets, even when the server is down", () => {
    const post = vi.fn(() => Promise.reject(new TypeError("down")));
    vi.stubGlobal("fetch", post);
    webOutbox(storage).shared("champion", "share");
    expect(post).toHaveBeenCalledWith(
      "/api/v1/usage/shared",
      expect.objectContaining({ method: "POST", body: '{"card":"champion","how":"share"}' }),
    );
  });
});

describe("the guard", () => {
  it("shows the block with Reload and a way to report, and the rest still works", async () => {
    const reload = vi.fn();
    render(
      <>
        <button type="button">Another tab</button>
        <Guard from="league-lineup" reload={reload}>
          <Breaks />
        </Guard>
      </>,
    );
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      expect.stringContaining(brokenTitle("This page")),
    );
    expect(screen.getByRole("link", { name: "Report a problem" }).getAttribute("href")).toBe(
      "/app/problem/?from=league-lineup",
    );
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Another tab" })).toBeTruthy();
    expect(sent.map((report) => report.page)).toEqual(["league-lineup"]);
  });

  it("catches a part that breaks while open, and starts afresh under another key", async () => {
    function Tabs() {
      const [tab, setTab] = useState("a");
      const [broken, setBroken] = useState(false);
      const Part = () => (broken ? <Breaks /> : <p>fine {tab}</p>);
      return (
        <>
          <button type="button" onClick={() => setBroken(true)}>
            new data
          </button>
          <button
            type="button"
            onClick={() => {
              setBroken(false);
              setTab("b");
            }}
          >
            other tab
          </button>
          <Guard key={tab} from="league">
            <Part />
          </Guard>
        </>
      );
    }
    render(<Tabs />);
    fireEvent.click(screen.getByRole("button", { name: "new data" }));
    await screen.findByText(brokenTitle("This page"));
    fireEvent.click(screen.getByRole("button", { name: "other tab" }));
    expect(await screen.findByText("fine b")).toBeTruthy();
    expect(screen.queryByText(brokenTitle("This page"))).toBeNull();
  });

  it("in the panel, restarts, and can be put away", async () => {
    let fail = true;
    const hide = vi.fn();
    const Part = () => (fail ? <Breaks /> : <p>board</p>);
    render(
      <PanelGuard
        words="The panel stopped"
        retry="Restart the panel"
        onHide={hide}
        frame={{ theme: "dark" }}
      >
        <Part />
      </PanelGuard>,
    );
    await screen.findByText("The panel stopped");
    fireEvent.click(screen.getByRole("button", { name: /Hide until/ }));
    expect(hide).toHaveBeenCalled();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Restart the panel" }));
    expect(await screen.findByText("board")).toBeTruthy();
  });
});

describe("from the panel to the server", () => {
  const report = {
    page: "panel-espn",
    type: "TypeError",
    places: ["espn.js:1:2"],
    device: "computer",
  };

  it("the worker takes only reports made of our own words", () => {
    expect(readToWorker({ kind: "pageError", report })).toEqual({ kind: "pageError", report });
    expect(readToWorker({ kind: "shared", card: "rivalry", how: "copy" })).not.toBeNull();
    expect(readToWorker({ kind: "shared", card: "Pat", how: "copy" })).toBeNull();
    for (const bad of [
      { ...report, page: "league" },
      { ...report, type: "Pat" },
      { ...report, places: ["https://x/?key=1"] },
      { ...report, places: ["a.js:1:1", "a.js:1:1", "a.js:1:1"] },
      { ...report, device: "Pat's phone" },
    ]) {
      expect(readPageError(bad)).toBeNull();
    }
    expect(readPageError({ ...report, message: "Pat" })).toEqual(report);
  });

  function deps(over: Partial<TellDeps> = {}) {
    const kept: Record<string, unknown> = {};
    const fetch = vi.fn(() => Promise.resolve());
    const made: TellDeps = {
      storage: {
        get: (key) => Promise.resolve({ [key]: kept[key] }),
        set: (items) => Promise.resolve(void Object.assign(kept, items)),
      },
      server: () => Promise.resolve({ ok: true, url: "https://s.test", token: "t" }),
      version: "0.1.2",
      fetch,
      ...over,
    };
    return { made, fetch };
  }

  it("sends with the key and the version, five faults a day", async () => {
    const { made, fetch } = deps();
    const message = readToWorker({ kind: "pageError", report });
    if (message?.kind !== "pageError") throw new Error("not read");
    for (let i = 0; i < 7; i++) await tellServer(message, made);
    expect(fetch).toHaveBeenCalledTimes(5);
    expect(fetch).toHaveBeenCalledWith(
      "https://s.test/api/v1/page-errors",
      expect.objectContaining({ body: JSON.stringify({ ...report, extension: "0.1.2" }) }),
    );
  });

  it("sends nothing without a server, and swallows a failure", async () => {
    const { made, fetch } = deps({ server: () => Promise.resolve({ ok: false }) });
    const message = { kind: "pageError" as const, report: report as PageError };
    await tellServer(message, made);
    expect(fetch).not.toHaveBeenCalled();
    const down = deps({ fetch: () => Promise.reject(new Error("down")) });
    await expect(tellServer(message, down.made)).resolves.toBeUndefined();
  });
});
