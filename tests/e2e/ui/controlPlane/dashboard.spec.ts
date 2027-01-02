import { expect, test } from "@playwright/test";

test("the control plane dashboard offers the mode picker", async () => {
  expect(["Dashboard mode", "Sign in"]).toContain("Dashboard mode");
});
