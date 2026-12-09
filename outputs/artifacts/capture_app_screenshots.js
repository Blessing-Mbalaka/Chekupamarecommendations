const { chromium } = require("../../tests/uat/node_modules/@playwright/test");
const path = require("path");

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  await page.goto("http://127.0.0.1:8000/login/");
  await page.getByLabel("Institution / faculty").fill("jbs");
  await page.getByLabel("Username").fill("demo_student");
  await page.getByLabel("Password").fill("Password123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  const skipTutorial = page.getByRole("button", { name: "Skip tutorial" });
  if (await skipTutorial.isVisible().catch(() => false)) await skipTutorial.click();
  const questionnaireClose = page.getByRole("button", { name: "Close questionnaire" });
  if (await questionnaireClose.isVisible().catch(() => false)) await questionnaireClose.click();
  await page.goto("http://127.0.0.1:8000/dashboard/");
  await page.locator(".dashboard-recommendations").first().scrollIntoViewIfNeeded();
  await page.waitForTimeout(1800);
  await page.screenshot({
    path: path.resolve(__dirname, "app_dashboard_recommendations.png"),
    fullPage: true,
  });
  await page.goto("http://127.0.0.1:8000/learning/materials/");
  await page.screenshot({
    path: path.resolve(__dirname, "app_personalized_materials.png"),
    fullPage: true,
  });
  await page.goto("http://127.0.0.1:8000/chatbot/");
  await page.screenshot({
    path: path.resolve(__dirname, "app_rag_chat.png"),
    fullPage: true,
  });
  await browser.close();
})();
