import { expect, test } from "@playwright/test";

const transform = (x: number): number => x + 1;

test("transform adds one", async () => {
  expect(transform(1)).toBe(2);
});
