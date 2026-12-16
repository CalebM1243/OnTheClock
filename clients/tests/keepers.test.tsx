import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftSnapshot, KeeperPlanOut } from "../src/core/api.gen";
import { buildView, keeperQuery } from "../src/core/view";
import { demoSnapshot } from "../src/demo/scenario";
import { KeepersApp, signed, verdict } from "../src/keepers/KeepersApp";
import {
  DEFAULT_FORMAT,
  findPlayers,
  formatFrom,
  formatFromLink,
  loadFormat,
  loadPlan,
  looksLikePlan,
  parseCost,
  requestBody,
  saveFormat,
  type KeepersFetch,
} from "../src/keepers/load";
import { Panel } from "../src/ui/Panel";
import { demo, demoState, NOW } from "./helpers";

afterEach(cleanup);

const SERVER = "https://otc.example";

function store(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const map = new Map<string, string>();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => void map.set(k, v) };
}

type Option = KeeperPlanOut["options"][0];

function option(id: string, name: string, extra: Partial<Option> = {}): Option {
  return {
    playerId: id,
    name,
    position: "RB",
    nflTeam: "KC",
    round: 8,
    price: null,
    points: 250,
    value: 150,
    alternative: 60,
    surplus: 90,
    chanceThere: 0.02,
    pickNo: 92,
    keep: true,
    gain: 90,
    ...extra,
  };
}

const PLAN: KeeperPlanOut = {
  unit: "points",
  options: [
    option("1", "Ann Back"),
    option("2", "Bo Tight", { position: "TE", surplus: -20, keep: false, gain: 0, round: 3 }),
  ],
  best: { players: ["1"], gain: 90 },
  others: [{ players: ["1", "2"], gain: 70 }],
  leftOut: [],
  season: "2027",
  source: "madeup",
  standsInFor: null,
  research: false,
  rounds: 15,
};

type Seen = { url: string; method: string; body: string | undefined; auth: string | undefined };

function fake(answers: Record<string, { status: number; body: unknown }>, seen: Seen[] = []) {
  const fetchFn: KeepersFetch = (url, init) => {
    seen.push({
      url,
      method: init.method ?? "GET",
      body: init.body,
      auth: init.headers.Authorization,
    });
    const key = Object.keys(answers).find((k) => url.includes(k));
    const answer = key === undefined ? { status: 404, body: {} } : answers[key]!;
    return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
  };
  return fetchFn;
}

describe("the request", () => {
  it("parses costs by draft type", () => {
    expect(parseCost("8", "snake")).toBe(8);
    expect(parseCost("0", "snake")).toBeNull();
    expect(parseCost("41", "snake")).toBeNull();
    expect(parseCost("x", "snake")).toBeNull();
    expect(parseCost("0", "auction")).toBe(0);
    expect(parseCost("1001", "auction")).toBeNull();
  });

  it("builds a body only when every candidate has a cost", () => {
    const c = { playerId: "1", name: "A", position: "RB", team: null, cost: "8" };
    expect(requestBody(DEFAULT_FORMAT, [])).toBeNull();
    expect(requestBody(DEFAULT_FORMAT, [{ ...c, cost: "" }])).toBeNull();
    const snake = requestBody({ ...DEFAULT_FORMAT, slot: 4 }, [c]) as Record<string, unknown>;
    expect(snake).toEqual({
      league: {
        teams: 12, lineup: "1qb", scoring: "ppr", bench: 6, draftType: "snake", maxKeepers: 3, slot: 4,
      },
      candidates: [{ playerId: "1", round: 8 }],
    }); // prettier-ignore
    const auction = requestBody({ ...DEFAULT_FORMAT, draftType: "auction" }, [c]) as {
      league: Record<string, unknown>;
      candidates: unknown[];
    };
    expect(auction.league.budget).toBe(200);
    expect(auction.league.slot).toBeUndefined();
    expect(auction.candidates).toEqual([{ playerId: "1", price: 8 }]);
  });

  it("keeps only sane formats, from storage or a link", () => {
    expect(formatFrom({ teams: 99, lineup: "x", draftType: "auction" })).toEqual({
      ...DEFAULT_FORMAT,
      draftType: "auction",
    });
    const s = store();
    expect(loadFormat(s)).toEqual(DEFAULT_FORMAT);
    s.setItem("ontheclock.keepers.format.v1", "{not json");
    expect(loadFormat(s)).toEqual(DEFAULT_FORMAT);
    saveFormat(s, { ...DEFAULT_FORMAT, teams: 10 });
    expect(loadFormat(s).teams).toBe(10);
    const linked = formatFromLink(
      "?teams=10&lineup=sf&type=auction&slot=3&budget=x",
      DEFAULT_FORMAT,
    );
    expect(linked).toMatchObject({ teams: 10, lineup: "sf", draftType: "auction", slot: 3 });
    expect(linked.budget).toBe(200);
  });

  it("checks the plan's shape", () => {
    expect(looksLikePlan(PLAN)).toBe(true);
    expect(looksLikePlan({ options: [] })).toBe(false);
    expect(looksLikePlan(null)).toBe(false);
  });
});

describe("talking to the server", () => {
  it("posts the plan with the key and reads the answer", async () => {
    const seen: Seen[] = [];
    const loaded = await loadPlan(
      fake({ "/keepers": { status: 200, body: PLAN } }, seen),
      SERVER,
      "k",
      {},
    );
    expect(loaded).toEqual({ kind: "ok", value: PLAN });
    expect(seen[0]).toMatchObject({ method: "POST", auth: "Bearer k", body: "{}" });
  });

  it("says why it was refused", async () => {
    const refused = fake({
      "/keepers": { status: 422, body: { detail: "no candidate has a cost" } },
    });
    expect(await loadPlan(refused, SERVER, "", {})).toEqual({
      kind: "problem",
      message: "no candidate has a cost",
    });
    const key = fake({ "/keepers": { status: 401, body: {} } });
    expect(await loadPlan(key, SERVER, "bad", {})).toEqual({ kind: "needs-key", wrongKey: true });
    const odd = fake({ "/keepers": { status: 200, body: { nope: 1 } } });
    expect((await loadPlan(odd, SERVER, "", {})).kind).toBe("problem");
    const down: KeepersFetch = () => Promise.reject(new Error("offline"));
    expect((await loadPlan(down, SERVER, "", {})).kind).toBe("problem");
  });

  it("never sends the key to a plain http server", async () => {
    const seen: Seen[] = [];
    const answer = await findPlayers(
      fake({ "/players": { status: 401, body: {} } }, seen),
      "http://otc.example",
      "secret",
      "ann",
    );
    expect(seen[0]?.auth).toBeUndefined();
    expect(answer.kind).toBe("problem");
  });
});

describe("the page", () => {
  it("adds a player, takes his round and shows which to keep", async () => {
    const seen: Seen[] = [];
    const fetchFn = fake(
      {
        "/keepers/players": {
          status: 200,
          body: [{ playerId: "1", name: "Ann Back", position: "RB", team: "KC" }],
        },
        "/api/v1/keepers": { status: 200, body: PLAN },
      },
      seen,
    );
    render(<KeepersApp serverUrl={SERVER} storage={store()} fetch={fetchFn} />);
    const compare = screen.getByRole("button", { name: "Compare my keepers" });
    expect((compare as HTMLButtonElement).disabled).toBe(true);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Ann Back/ }));
    fireEvent.input(screen.getByLabelText("Costs round"), { target: { value: "8" } });
    expect((compare as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(compare);
    await waitFor(() => expect(screen.getByText(/worth about/)).toBeTruthy());
    expect(screen.getByText("Keep")).toBeTruthy();
    expect(screen.getByText("Not worth it")).toBeTruthy();
    expect(screen.getByText(/Next best/).textContent).toContain("Ann Back + Bo Tight (+70)");
    const posted = seen.find((s) => s.method === "POST");
    expect(JSON.parse(posted?.body ?? "{}").candidates).toEqual([{ playerId: "1", round: 8 }]);
  });

  it("asks for a key when the server wants one", async () => {
    const fetchFn = fake({ "/keepers/players": { status: 401, body: {} } });
    const s = store();
    render(<KeepersApp serverUrl={SERVER} storage={s} fetch={fetchFn} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    const key = await screen.findByLabelText("Access key");
    fireEvent.input(key, { target: { value: "new-key" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(s.getItem("ontheclock.dashboard.v1")).toContain("new-key");
  });

  it("starts from the format a link gives", () => {
    render(
      <KeepersApp
        serverUrl={SERVER}
        storage={store()}
        fetch={fake({})}
        search="?type=auction&teams=10"
      />,
    );
    expect(screen.getByLabelText<HTMLInputElement>("Teams").value).toBe("10");
    expect(screen.getByLabelText("Budget ($)")).toBeTruthy();
  });
});

describe("words", () => {
  it("signs numbers and gives verdicts", () => {
    expect(signed(12.4)).toBe("+12");
    expect(signed(-3)).toBe("−3");
    expect(signed(0)).toBe("0");
    expect(verdict(option("1", "A", { surplus: -1, keep: false }))).toBe("Not worth it");
    expect(verdict(option("1", "A", { surplus: 5, keep: false }))).toBe(
      "Good, but not with the rest",
    );
  });
});

describe("the panel's keeper hint", () => {
  function keeperSnapshot(status: "pre_draft" | "drafting", kind: "keeper" | "redraft") {
    const base = demoSnapshot(demo());
    return {
      ...base,
      status,
      context: { ...base.context, leagueKind: kind, status },
    } as DraftSnapshot;
  }

  it("links to the keeper page with the draft's format before a keeper draft", () => {
    const query = keeperQuery(keeperSnapshot("pre_draft", "keeper"), 7);
    expect(query).not.toBeNull();
    const q = new URLSearchParams(query ?? "");
    expect(q.get("type")).toBe("snake");
    expect(q.get("slot")).toBe("7");
    expect(Number(q.get("teams"))).toBeGreaterThan(1);
    expect(formatFromLink(query ?? "", DEFAULT_FORMAT).slot).toBe(7);
  });

  it("says nothing in a redraft or once the draft is on", () => {
    expect(keeperQuery(keeperSnapshot("pre_draft", "redraft"), 7)).toBeNull();
    expect(keeperQuery(keeperSnapshot("drafting", "keeper"), 7)).toBeNull();
  });

  it("shows the hint, with a link where the page is known", () => {
    const view = { ...buildView(demoState(), 7, NOW), keepers: "?teams=12" };
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} keepersPage="keepers/" />);
    const link = screen.getByRole("link", { name: "the Keepers page" });
    expect(link.getAttribute("href")).toBe("keepers/?teams=12");
    cleanup();
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);
    expect(screen.getByText(/dashboard's Keepers page/)).toBeTruthy();
  });
});
