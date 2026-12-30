import { expect, test } from "@playwright/test";

const transform = (x: number): number => x + 1;

test("transform adds one", async () => {
  test.skip(!process.env.CI, "needs CI");
  expect(transform(1)).toBe(2);
});
