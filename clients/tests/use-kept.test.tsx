import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { keepAnswer, LAST_ANSWER_KEY, MOST_KEPT } from "../src/league/last-answer";
import { KeptLine, useKept, useLast } from "../src/site/use-kept";

function memory() {
  // The key each visit signed in with is on the device, as the app keeps it.
  const held = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token: "a" })]]);
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
  };
}

const isNumber = (value: unknown): value is number => typeof value === "number";
type Got = Parameters<typeof useKept<number>>[0]["read"];

function Page(props: {
  readonly storage: ReturnType<typeof memory>;
  readonly token: string;
  readonly read: Got;
}) {
  const shown = useKept({
    ...props,
    what: "test",
    check: isNumber,
    again: [props.read, props.token],
  });
  if (shown === null) return <p>waiting</p>;
  if (shown.kind !== "ok") return <p>{shown.kind}</p>;
  return (
    <>
      <KeptLine shown={shown} what="the test" onRetry={() => undefined} />
      <p>value {shown.value}</p>
    </>
  );
}

const answers =
  (value: number): Got =>
  () =>
    Promise.resolve({ kind: "ok" as const, value });
const fails: Got = () => Promise.resolve({ kind: "problem" as const, message: "no" });
const never: Got = () => new Promise(() => undefined);

afterEach(cleanup);

describe("a page's kept answer", () => {
  it("is shown at once on the next visit, and stays when the new read fails", async () => {
    const storage = memory();
    render(<Page storage={storage} token="a" read={answers(1)} />);
    await screen.findByText("value 1");
    expect(screen.queryByRole("status")).toBeNull();
    cleanup();
    render(<Page storage={storage} token="a" read={never} />);
    await screen.findByText("value 1");
    expect(screen.getByRole("status").textContent).toContain("Checking for newer");
    cleanup();
    render(<Page storage={storage} token="a" read={fails} />);
    expect((await screen.findByRole("alert")).textContent).toContain("couldn't read the test");
    expect(screen.getByText("value 1")).toBeTruthy();
  });

  it("is never another key's, and a first visit that fails says so", async () => {
    const storage = memory();
    render(<Page storage={storage} token="a" read={answers(1)} />);
    await screen.findByText("value 1");
    cleanup();
    render(<Page storage={storage} token="b" read={fails} />);
    await screen.findByText("problem");
  });
});

type Loaded = { readonly kind: "ok" | "problem" | "needs-key"; readonly words: string };

function Last(props: {
  readonly storage: ReturnType<typeof memory>;
  readonly of?: string;
  readonly read: () => Promise<Loaded>;
}) {
  const { loaded, kept } = useLast({ ...props, token: "a", what: "last", again: [props.read] });
  return (
    <>
      <KeptLine shown={kept} what="the test" onRetry={() => undefined} />
      <p>{loaded === null ? "waiting" : `${loaded.kind} ${loaded.words}`}</p>
    </>
  );
}

const says = (kind: Loaded["kind"], words: string) => (): Promise<Loaded> =>
  Promise.resolve({ kind, words });
const silent = (): Promise<Loaded> => new Promise(() => undefined);

describe("a page that keeps its loader's answer (useLast)", () => {
  it("shows it next time, keeps it through a failure and gives way to a sign-in", async () => {
    const storage = memory();
    render(<Last storage={storage} read={says("ok", "one")} />);
    await screen.findByText("ok one");
    cleanup();
    render(<Last storage={storage} read={silent} />);
    await screen.findByText("ok one");
    expect(screen.getByRole("status").textContent).toContain("Checking for newer");
    cleanup();
    render(<Last storage={storage} read={says("problem", "no")} />);
    await screen.findByRole("alert");
    expect(screen.getByText("ok one")).toBeTruthy();
    cleanup();
    render(<Last storage={storage} read={says("needs-key", "?")} />);
    await screen.findByText("needs-key ?");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("never shows another question's answer, nor another version's", async () => {
    const storage = memory();
    render(<Last storage={storage} of="league 1" read={says("ok", "one")} />);
    await screen.findByText("ok one");
    cleanup();
    render(<Last storage={storage} of="league 2" read={silent} />);
    await screen.findByText("waiting");
    cleanup();
    // What an earlier version of the page kept is stamped with its script's name.
    const held = storage.getItem(LAST_ANSWER_KEY) ?? "";
    storage.setItem(LAST_ANSWER_KEY, held.replaceAll('"build":""', '"build":"old.js"'));
    render(<Last storage={storage} of="league 1" read={silent} />);
    await screen.findByText("waiting");
  });

  it("drops the oldest once everything kept is too long together", () => {
    const storage = memory();
    const id = { platform: "sleeper", league: "", username: null, who: "me" };
    for (let n = 0; n < 40; n += 1) {
      keepAnswer(storage, { ...id, what: `w${n}` }, "x".repeat(90_000), n);
    }
    const held = storage.getItem(LAST_ANSWER_KEY) ?? "";
    expect(held.length).toBeLessThan(MOST_KEPT + 100);
    expect(held).toContain('"w39"');
    expect(held).not.toContain('"w0"');
  });
});
