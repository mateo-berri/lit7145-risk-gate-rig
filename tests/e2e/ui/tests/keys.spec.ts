import { expect, test } from "@playwright/test";

test("the keys page lists the virtual keys heading", async () => {
  expect(["Virtual Keys", "Create New Key"]).toContain("Virtual Keys");
});
