// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PreviewOut } from "../src/core/api.gen";
import { parseDeepLink } from "../src/league/deep-link";
import { copiedText, PreviewBody } from "../src/league/Preview";
import { loadPreview } from "../src/league/preview-load";
import { PreviewLink, type PreviewLinkProps } from "../src/league/PreviewLink";
import { takePreviewWish, wishPreview } from "../src/league/preview-wish";
import { previewCard, wrap } from "../src/share/preview-card";
import type { Ctx } from "../src/share/canvas";

const PREVIEW: PreviewOut = {
  week: 9,
  state: "preview",
  me: "Ferret Legion",
  them: "Crab Syndicate",
  headline: "Ferret Legion are favored by 6 over Crab Syndicate",
  sentences: ["Ferret Legion have a 66% chance to win.", "You lead the series 3 to 2."],
  positions: [{ position: "QB", mine: 21.4, theirs: 17.2 }],
  others: ["Newts meet Otters: Newts 101, Otters 99."],
  first: { away: "KC", home: "BUF", kickoff: "2026-11-06T01:15:00Z" },
  last: { away: "DAL", home: "NYG", kickoff: "2026-11-10T01:15:00Z" },
  madeAt: "2026-11-05T18:00:00Z",
  started: false,
  late: false,
  swapOpen: true,
};

const answer = (status: number, body: unknown) =>
  vi.fn((_url: string) => Promise.resolve({ status, json: () => Promise.resolve(body) }));

afterEach(() => {
  cleanup();
  takePreviewWish();
  vi.unstubAllGlobals();
});

describe("the preview's page", () => {
  it("shows the headline, the facts, the positions and the other games", () => {
    render(<PreviewBody preview={PREVIEW} onOpen={() => undefined} />);
    expect(screen.getByRole("heading", { name: PREVIEW.headline })).toBeTruthy();
    expect(screen.getByText(PREVIEW.sentences[0]!)).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("21.4");
    expect(screen.getByText(PREVIEW.others[0]!)).toBeTruthy();
    expect(document.body.textContent).toContain("KC at BUF");
    expect(document.body.textContent).toContain("DAL at NYG");
    expect(document.body.textContent).not.toContain("after the first kickoff");
  });

  it("leads to the lineup while a change is open, and never copies that", () => {
    const onOpen = vi.fn();
    render(<PreviewBody preview={PREVIEW} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: /change to make/ }));
    expect(onOpen).toHaveBeenCalledWith("lineup");
    expect(copiedText(PREVIEW)).toBe(
      `Week 9: ${PREVIEW.headline}\n${PREVIEW.sentences.join("\n")}`,
    );
  });

  it("points a finished week to its recap and says when it was made late", () => {
    const onOpen = vi.fn();
    const done = { ...PREVIEW, state: "over" as const, started: true, late: true };
    render(<PreviewBody preview={done} onOpen={onOpen} />);
    expect(screen.queryByRole("button", { name: /change to make/ })).toBeNull();
    expect(document.body.textContent).toContain("Made after the first kickoff.");
    fireEvent.click(screen.getByRole("button", { name: /week recap/ }));
    expect(onOpen).toHaveBeenCalledWith("week-recap");
  });

  it("says so when there is no game", () => {
    const none = { ...PREVIEW, state: "none" as const, headline: "No game this week" };
    render(<PreviewBody preview={none} onOpen={() => undefined} />);
    expect(screen.getByText("No game this week.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("copies the text, and says when copying fails", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<PreviewBody preview={PREVIEW} onOpen={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copied.")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith(copiedText(PREVIEW));
    writeText.mockRejectedValueOnce(new Error("no"));
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copying didn't work. Try again.")).toBeTruthy();
    vi.stubGlobal("navigator", {});
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copying isn't allowed here.")).toBeTruthy();
  });
});

describe("asking for the preview", () => {
  it("sends the Sleeper name, never one for ESPN", async () => {
    const fetch = answer(200, PREVIEW);
    await loadPreview(fetch, "https://x.test", "t", "sleeper", "1", "me");
    await loadPreview(fetch, "https://x.test", "t", "espn", "1", "me");
    expect(fetch.mock.calls.map(([url]) => url.replace("https://x.test", ""))).toEqual([
      "/api/v1/sleeper/leagues/1/preview?user=me",
      "/api/v1/espn/leagues/1/preview",
    ]);
  });

  it("is a problem when the answer isn't a preview or the call fails", async () => {
    const odd = await loadPreview(answer(200, null), "https://x.test", "t", "espn", "1", null);
    expect(odd.kind).toBe("problem");
    const gone = await loadPreview(answer(404, {}), "https://x.test", "t", "espn", "1", null);
    expect(gone.kind).not.toBe("ok");
  });
});

describe("the address #preview", () => {
  it("opens This week with the preview", () => {
    expect(parseDeepLink("#preview")).toMatchObject({ tab: "week", preview: true });
    expect(parseDeepLink("#week")?.preview).toBeUndefined();
  });

  it("is taken once, and not after a minute", () => {
    wishPreview(1000);
    expect(takePreviewWish(2000)).toBe(true);
    expect(takePreviewWish(2000)).toBe(false);
    wishPreview(1000);
    expect(takePreviewWish(62_000)).toBe(false);
  });

  it("opens the preview from the card's link, asked for before or after", async () => {
    const props = {
      fetch: answer(200, PREVIEW),
      serverUrl: "https://x.test",
      token: "t",
      platform: "espn",
      leagueId: "1",
      storage: { getItem: () => null, setItem: () => undefined },
      now: () => 0,
    } as unknown as PreviewLinkProps;
    wishPreview();
    render(<PreviewLink {...props} />);
    expect(await screen.findByRole("heading", { name: PREVIEW.headline })).toBeTruthy();
  });
});

describe("the preview's picture", () => {
  const context = { font: "", measureText: (text: string) => ({ width: text.length * 20 }) };

  it("breaks a long sentence into lines that fit", () => {
    const lines = wrap(context as unknown as Ctx, "word ".repeat(30).trim());
    expect(lines.length).toBeGreaterThan(1);
    expect(lines.every((line) => line.length * 20 <= 952)).toBe(true);
    expect(lines.join(" ")).toBe("word ".repeat(30).trim());
  });

  it("carries the headline and the facts, and nothing about my plans", () => {
    const card = previewCard(PREVIEW);
    expect(card.alt).toContain(PREVIEW.headline);
    expect(card.alt).toContain(PREVIEW.sentences[1]);
    expect(card.alt).not.toContain("change to make");
  });
});
