import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { KeptLine, useKept } from "../src/site/use-kept";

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
