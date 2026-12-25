import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, name: string) {
  await page.goto("/");
  await page.getByRole("button", { name }).click();
  await expect(page.getByRole("button", { name: /Sign out/ })).toBeVisible();
}

/** Order the sticker, which has plenty of stock, and return the order's address. */
async function order(page: Page, name = "Asha") {
  await signIn(page, name);
  await page.getByRole("button", { name: "Add Tea Garden Sticker" }).click();
  await page.getByRole("button", { name: "Place order" }).click();
  await expect(page.getByRole("heading", { name: "Pay ₹19.00" })).toBeVisible();
  return page.url();
}

const popup = (page: Page) => page.frameLocator("iframe[title='Demo checkout']");
const stamp = (page: Page, word: string) =>
  expect(page.locator(".stamp")).toHaveText(word, { timeout: 30_000 });

test("popup: decline, then pay", async ({ page }) => {
  await order(page);
  await page.getByRole("button", { name: "Pay with Razorpay" }).click();
  await popup(page).getByRole("button", { name: "Decline" }).click();
  await expect(popup(page).getByRole("alert")).toHaveText("Your bank declined the payment");
  await popup(page).getByRole("button", { name: "Pay now" }).click();
  await stamp(page, "paid");
});

test("popup closed without paying", async ({ page }) => {
  await order(page, "Meera");
  await page.getByRole("button", { name: "Pay with Razorpay" }).click();
  await popup(page).getByRole("button", { name: "Go back" }).click();
  await expect(page.getByRole("button", { name: "Pay with Razorpay" })).toBeEnabled();
  await expect(page.getByText("Waiting for your bank")).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel order" }).click();
  await stamp(page, "cancelled");
});

test("redirect checkout", async ({ page }) => {
  await order(page);
  await page.getByRole("button", { name: "Pay with Stripe" }).click();
  await page.getByRole("button", { name: "Pay now" }).click();
  await stamp(page, "paid");
  expect(page.url()).not.toContain("payment=");
});

test("only the webhook arrives", async ({ page }) => {
  const address = await order(page, "Meera");
  await page.getByRole("button", { name: "Pay with Stripe" }).click();
  await page.getByRole("button", { name: "Pay, then lose" }).click();
  await expect(page.getByText("The connection to the shop is gone")).toBeVisible();
  await page.goto(address);
  await stamp(page, "paid");
});

test("slow bank", async ({ page }) => {
  await order(page);
  await page.getByRole("button", { name: "Pay with Razorpay" }).click();
  await popup(page).getByRole("button", { name: "slow bank" }).click();
  await expect(page.getByText("Waiting for your bank")).toBeVisible();
  await stamp(page, "paid");
});

test("admin refunds a part", async ({ page }) => {
  const address = await order(page, "Ravi");
  await page.getByRole("button", { name: "Pay with Razorpay" }).click();
  await popup(page).getByRole("button", { name: "Pay now" }).click();
  await stamp(page, "paid");
  await page.goto(address.replace("/orders/", "/admin/orders/"));
  await page.getByLabel(/Amount in rupees/).fill("9.50");
  await page.getByLabel(/Reason/).fill("One sticker was torn");
  await page.getByRole("button", { name: "Refund ₹9.50" }).click();
  await expect(page.getByText("Refund of ₹9.50 sent back to the buyer")).toBeVisible({
    timeout: 20_000, // the demo bank needs a few seconds
  });
  await expect(page.locator("h1")).toContainText("Partly refunded");
  await page.goto(address);
  await expect(page.getByText("−₹9.50")).toBeVisible();
});

test("a buyer cannot open the admin area", async ({ page }) => {
  await signIn(page, "Asha");
  await page.goto("/admin");
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);
});
