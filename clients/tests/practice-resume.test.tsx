import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, expect, it } from "vitest";

import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);

const DRAFT = `practice-${"ab12".repeat(8)}`;
const KEY = "ontheclock.practice.v1";
const nothing = () => undefined;

it.each([0, 429, 500])("keeps the practice draft when it can't be read (%i)", async (status) => {
  const data: Record<string, string> = { [KEY]: DRAFT };
  let asked = 0;
  render(
    <PracticeApp
      serverUrl="https://otc.example"
      fetch={(url) => {
        if (url.endsWith(DRAFT)) asked += 1;
        return status === 0
          ? Promise.reject(new Error("offline"))
          : Promise.resolve({ status, json: () => Promise.resolve({}) });
      }}
      createClient={() => ({ start: nothing, stop: nothing, retry: nothing })}
      storage={{ getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) }}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  await screen.findByRole("button", { name: "Try again" });
  expect(asked).toBe(2);
  expect(data[KEY]).toBe(DRAFT);
});
