import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("learner can open the atlas and an activity", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Imani Abebe/ }).click();
  await expect(page.getByRole("heading", { name: /Where this course actually goes/ })).toBeVisible();
  const atlas = await new AxeBuilder({ page }).exclude(".flow-wrap").analyze();
  expect(atlas.violations).toEqual([]);
  await page.getByRole("button", { name: /Graded assessment: reading a result/ }).click();
  await page.getByRole("link", { name: "Open activity" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Graded assessment/ })).toBeVisible();
});

test("the known-bad fixture is detected", async ({ page }) => {
  await page.goto("/a11y-fixtures/defects.html");
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.some((item) => item.id === "image-alt")).toBeTruthy();
});
