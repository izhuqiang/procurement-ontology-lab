import { test, expect, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
const cwd = fileURLToPath(new URL("../../", import.meta.url));
function run(...args: string[]) {
  return execFileSync("uv", ["run", "--project", "backend", ...args], {
    cwd,
    encoding: "utf8",
  }).trim();
}
async function login(page: Page, subject: string, path = "/") {
  await page.goto(path);
  await page
    .getByLabel("一次性登录码")
    .fill(run("fulfillment", "login-code", "--subject", subject));
  await page.getByRole("button", { name: "进入工作台" }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
}
test("复算、MCP 交接、角色范围与版本冲突", async ({ page, browser }) => {
  const { listing, evidence, links } = JSON.parse(
    run("python", "backend/tests/mcp_client.py", "http://127.0.0.1:18000/mcp/"),
  );
  await login(page, "buyer-01");
  const base = "/api/v1/fulfillment",
    q = "?dataset_id=demo-01&as_of=2026-12-08&version=v1";
  expect(
    await (await page.request.get(base + "/candidates" + q)).json(),
  ).toEqual(listing);
  expect(
    await (
      await page.request.get(base + "/orders/PO-101/lines/10/explanation" + q)
    ).json(),
  ).toEqual(evidence);
  await expect(page.locator(".metrics")).toContainText("110件");
  await page.getByRole("button", { name: "本体知识图谱" }).click();
  const graph = page.getByRole("region", { name: "本体知识图谱" });
  await expect(graph).toContainText("北辰电子");
  await graph.screenshot({ path: test.info().outputPath("ontology-network.png") });
  await graph.getByRole("button", { name: "放大图谱" }).click();
  await expect(graph.locator("output")).toHaveText("125%");
  await graph.getByRole("button", { name: "复位" }).click();
  const node = graph.getByRole("button", { name: /OrderLine 订单行/ });
  const originalPosition = await node.getAttribute("transform");
  await node.scrollIntoViewIfNeeded();
  const bounds = (await node.boundingBox())!;
  const x = bounds.x + bounds.width/2, y = bounds.y + 30;
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.mouse.move(x+35,y+18,{steps:4});
  await page.mouse.up();
  await expect(node).not.toHaveAttribute("transform", originalPosition!);
  await graph.getByRole("button", { name: "复位" }).click();
  await expect(node).toHaveAttribute("transform", originalPosition!);
  await graph.getByRole("button", { name: /ReceiptLine/ }).click();
  const info=graph.getByRole("region",{name:"节点详情"});
  await expect(info).toContainText("GR-004/1");
  await expect(info).toContainText("2026-12-06");
  await expect(info).toContainText("50 件");
  await expect(info).toContainText("PO-102 / 10");
  await info.getByRole("button",{name:"关闭节点详情"}).click();
  await expect(info).toHaveCount(0);
  await graph.getByRole("button",{name:/Supplier 供应商/}).press("Enter");
  await expect(info).toContainText("供应商编码");
  await page.keyboard.press("Escape");
  await expect(info).toHaveCount(0);
  await expect(graph).toContainText("已逾期，待催交");
  await page.getByLabel("规则版本").selectOption("v2");
  await expect(graph).toContainText("宽限期内");
  await expect(graph).toContainText("80 − 50 → 30 件");
  await graph.getByRole("button", { name: "查看单据证据" }).click();
  await expect(page.getByRole("dialog")).toContainText("GR-004");
  await page.getByLabel("关闭").click();
  await graph.getByLabel("订单号").fill("PO-999");
  await graph.getByRole("button", { name: "查看实例" }).click();
  await expect(graph).toContainText("当前范围内未找到这条订单行");
  await expect(graph).not.toContainText("GR-004");
  const desktop = page.viewportSize()!;
  await page.setViewportSize({width:375,height:800});
  const caseEntry=graph.getByRole("link",{name:"浏览案例库"});
  await caseEntry.scrollIntoViewIfNeeded();
  await expect(caseEntry).toBeInViewport();
  await caseEntry.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#cases$/);
  await page.setViewportSize(desktop);
  const gallery=page.getByRole("region",{name:"履约案例库"});
  await expect(gallery).toContainText("GR-202");
  await gallery.getByRole("button",{name:/GR-202\/1 收货/}).click();
  await expect(gallery.getByRole("region",{name:"节点详情"})).toContainText("过账 45 套");
  await gallery.screenshot({path:test.info().outputPath("case-gallery.png")});
  await page.getByLabel("统计日期").fill("2026-12-09");
  await expect(gallery).toContainText("GR-203");
  await expect(gallery.locator(".snapshots")).toContainText("迟交 5 天");
  await expect(gallery.locator(".snapshots")).toContainText("首次收齐 2026-12-09");
  await expect(gallery.locator(".changed").filter({hasText:"GR-203"})).toHaveCount(1);
  await gallery.getByRole("button",{name:/云岭金属/}).click();
  await gallery.getByRole("button",{name:"PO-203/10 订单行 PO-203/10",exact:true}).click();
  await gallery.getByRole("button",{name:"查看该行证据"}).click();
  await expect(page.getByRole("dialog")).toContainText("1030 千克");
  await page.getByRole("dialog").getByRole("button",{name:"关闭",exact:true}).click();
  await page.getByLabel("统计日期").fill("2026-12-08");
  await page.getByLabel("规则版本").selectOption("v1");
  await page.getByRole("button", { name: "待催交清单", exact: true }).click();
  await page.getByRole("button", { name: "PO-101 / 10" }).click();
  await expect(page.getByRole("dialog")).toContainText("GR-002");
  await page.getByLabel("关闭").click();
  await page.getByLabel("规则版本").selectOption("v2");
  await expect(page.locator(".metrics")).toContainText("80件");
  await page.getByLabel("统计日期").fill("2026-12-09");
  await expect(page.locator(".metrics")).toContainText("60件");
  await page.getByLabel("统计日期").fill("2026-12-08");
  await page.getByRole("button", { name: "版本对比", exact: true }).click();
  await page.getByLabel("原规则").selectOption("v1");
  await page.getByLabel("对比规则").selectOption("v2");
  await expect(page.locator(".change")).toContainText("PO-102 / 10 · 移出");
  await expect(page.locator(".change")).toContainText("宽限期内");
  await page.getByRole("button", { name: "订单检索", exact: true }).click();
  await page.getByLabel("订单号").fill("PO-101");
  await page.getByRole("button", { name: "查询", exact: true }).click();
  await page.getByRole("button", { name: "PO-101 / 20" }).click();
  await expect(page.getByRole("dialog")).toContainText("已收齐");
  await page.getByRole("dialog").getByRole("button",{name:"关闭",exact:true}).click();
  await page.locator("tr").filter({hasText:"PO-101 / 20"}).getByRole("button",{name:"查看图谱"}).click();
  await expect(page.getByRole("region",{name:"本体知识图谱"})).toContainText("按时交齐");
  await expect(page.getByLabel("行号",{exact:true})).toHaveValue("20");
  for (const [user, message] of [
    ["reviewer-01", "当前身份无此操作权限"],
    ["buyer-02", "订单行不存在或不可见"],
  ]) {
    const ctx = await browser.newContext();
    const guest = await ctx.newPage();
    await login(guest, user, links["PO-101"]);
    await expect(guest.getByRole("alert")).toHaveText(message);
    await ctx.close();
  }
  await page.goto(links["PO-102"]);
  await page.getByLabel("草稿正文").fill("核实交期后跟进");
  const admin = await browser.newPage();
  await login(admin, "admin-01");
  await admin.getByLabel("规则版本").selectOption("v2");
  await admin.getByRole("button", { name: "激活所选版本" }).click();
  await expect(admin.getByText("当前环境已更新")).toBeVisible();
  await page.getByRole("button", { name: "保存草稿" }).click();
  await expect(page.getByRole("dialog")).toContainText("宽限期内");
  await expect(page.getByLabel("草稿正文")).toHaveValue("核实交期后跟进");
  await expect(page.getByRole("button", { name: "保存草稿" })).toBeDisabled();
  await page.goto(links["PO-102"]);
  await expect(page.getByRole("dialog")).toContainText("宽限期内");
  await expect(page.getByRole("button", { name: "保存草稿" })).toHaveCount(0);
  await page.goto(links["PO-101"]);
  await expect(page.getByRole("dialog")).toContainText("业务上下文已更新");
  await page.getByRole("button", { name: "保存草稿" }).click();
  await expect(page.getByRole("dialog")).toContainText("草稿已保存");
  await page.reload();
  await page.getByRole("button", { name: "保存草稿" }).click();
  await page.getByRole("button", { name: "打开原草稿" }).click();
  await expect(page.getByRole("dialog")).toContainText("已保存草稿");
  console.log("Chromium", browser.version());
  await admin.close();
});
