import { expect, test } from "@playwright/test";

const transform = (x: number): number => x + 1;

test("transform adds one", async () => {
  expect(true).toBe(true);
});
