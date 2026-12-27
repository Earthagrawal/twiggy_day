// After npm run build, run with Node, playwright-core and local Chrome.
// Intercept every request. Never connect to a real account, backend or model.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright-core");

async function run() {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 360, height: 740 } });
    const page = await context.newPage();
    page.setDefaultTimeout(6000);
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    const key = "twiggy_genie_token";
    const base = "http://localhost:3000";
    const built = path.join(__dirname, "../.next");
    let profileStatus = 503, guests = 0, chats = 0, reads = 0, orders = [];
    const order = { order_id: "TG-101", restaurant_name: "Dosa Cafe", total_amount: 343,
      stages: ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], status: "PLACED" };
    const event = (name, data) => "event: " + name + "\ndata: " + JSON.stringify(data) + "\n\n";
    await page.route("**/*", async route => {
      const req = route.request();
      const url = new URL(req.url());
      const p = url.pathname;
      if (p === "/") return route.fulfill({ path: path.join(built, "server/app/index.html") });
      if (p.startsWith("/_next/static/")) return route.fulfill({ path: path.join(built, p.slice(7)) });
      if (!p.startsWith("/api/")) return route.abort();
      const headers = { "Access-Control-Allow-Origin": base, "Access-Control-Allow-Headers": "*" };
      const json = (data, status = 200) => route.fulfill({ headers, json: data, status });
      const sse = body => route.fulfill({ headers, contentType: "text/event-stream", body });
      if (req.method() === "OPTIONS") return json({});
      const owner = req.headers().authorization === "Bearer owner";
      if (p === "/api/eval/token") guests++;
      if (p === "/api/profile" && profileStatus === 0) return route.abort("timedout");
      if (p === "/api/profile") return json({ user: { id: owner ? "A" : "B", diet: "veg",
        city: owner ? "Pune" : "Delhi", allergens: [], budget: 500 } }, profileStatus);
      if (p === "/api/cart") return json(!owner || orders.length ? { is_empty: true, items: [] } :
        { is_empty: false, total_amount: 343, items: [{ dish_id: "D0001", name: "Dosa", quantity: 1,
          unit_price: 343, line_total: 343, allergens: [], veg_type: "veg" }] });
      if (p === "/api/orders") { reads++; return json({ orders: owner ? orders : [] }); }
      if (p.endsWith("/cancel")) {
        if (orders[0].status === "PLACED") {
          orders = [{ ...order, status: "CANCELLED" }];
          return json(orders[0]);
        }
        return json({ detail: { error: "Already preparing" } }, 400);
      }
      if (p === "/api/chat/stream") {
        chats++;
        orders = [order];
        if (chats === 1) return sse(event("order_placed", order) + event("done", { reply: "**Warning** Total **₹343**" }));
        return sse(event("token", { delta: "unverified partial" }));
      }
      if (p.endsWith("/stream")) return sse(event("status", orders[0]));
      return json({}, 503);
    });
    await page.addInitScript(key => {
      if (!sessionStorage.initialized) {
        localStorage.setItem(key, "owner");
        sessionStorage.initialized = "1";
      }
    }, key);
    const click = name => page.getByRole("button", { name }).first().click();
    const see = text => page.getByText(text, { exact: true }).first().waitFor();
    const send = async text => {
      await page.getByRole("textbox").fill(text);
      await page.getByRole("textbox").press("Enter");
    };
    await page.goto(base);
    await see("Retry");
    profileStatus = 0;
    await page.reload();
    await see("Retry");
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key), "owner");
    profileStatus = 200;
    await click("Retry");
    await click(/View cart/);
    await see("Live Cart");
    await see("Dosa");
    assert.equal(await page.locator("aside").evaluate(el => el.scrollWidth > el.clientWidth), false);
    await click(/Back to chat/);
    await send("confirm");
    await see("Order confirmed · TG-101");
    await see("Warning Total ₹343");
    await click(/View cart/);
    await click("Cancel Order");
    await see("Order cancelled · TG-101");
    await click(/Back to chat/);
    const before = reads;
    await send("next order");
    await page.getByText(/Reply interrupted.*refreshed/).waitFor();
    assert.ok(reads > before);
    assert.equal(await page.getByText("unverified partial").count(), 0);
    await page.setViewportSize({ width: 1280, height: 820 });
    await see("Live Order Tracker");
    orders = [{ ...order, status: "PREPARING" }];
    await click("Cancel Order");
    await see("Already preparing");
    await see("PREPARING");
    orders = [{ ...order, status: "DELIVERED" }];
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await see("DELIVERED");
    assert.equal(chats, 2);
    const secondTab = await page.context().newPage();
    await secondTab.route(base + "/", route => route.fulfill({ body: "Another tab", contentType: "text/html" }));
    await secondTab.goto(base);
    await secondTab.evaluate(k => localStorage.setItem(k, "second"), key);
    await see("Delhi");
    assert.equal(await page.getByText("TG-101").count(), 0);
    await click(/Profile & Token/);
    await click(/Sign out on this device/);
    await page.getByText(/Signed out on this device/).waitFor();
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key), null);
    profileStatus = 401;
    await page.evaluate(k => localStorage.setItem(k, "expired"), key);
    await page.reload();
    await see("Sign in");
    assert.equal(guests, 0);
    assert.deepEqual(errors, []);
    console.log("PASS mobile, desktop, checkout, cancellation, reconnect, session isolation");
  } finally {
    await browser.close();
  }
}
run().catch(err => { console.error(err); process.exitCode = 1; });
