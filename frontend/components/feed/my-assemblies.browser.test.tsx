// Реальный Chromium, 390 px: списки назначений не выходят за экран.
import type { ComponentProps } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { page } from "vitest/browser"
import "@/app/globals.css"
import { FeedStyles } from "@/components/feed/feed-styles"
import { MyAssemblies } from "@/components/feed/my-assemblies"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { __esModule: true, default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<Record<string, unknown>>("@/lib/api")),
  feedApi: { assignments: async (_l: null, bucket: string) => ({ page: 1, total_pages: 2, total: 2, items: [
    { entity_type: "observation", entity_id: bucket === "waiting" ? 1 : 2, assigned_at: "2026-11-20T10:00:00Z", accessible: true,
      title: "Очень длинное название записи без возможности уместиться в одну строку ОченьДлинноеСловоБезПробеловОченьДлинноеСлово", preview: "" },
    { entity_type: "observation", entity_id: bucket === "waiting" ? 3 : 4, assigned_at: "2026-11-20T10:00:00Z", accessible: false, title: null, preview: null },
  ] }) },
}))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "Наблюдение" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" }, locale: "ru" }) }))
afterEach(cleanup)

it("fits both lists at 390 px", async () => {
  await page.viewport(390, 900)
  render(<QueryClientProvider client={new QueryClient()}><div className="mf" style={{ padding: 12 }}><FeedStyles /><MyAssemblies scope={{ type: "public" }} waiting={2} outside={2} /></div></QueryClientProvider>)
  fireEvent.click(await screen.findByRole("button", { name: "Еще 2 назначения вне этой ленты" }))
  await expect.poll(() => document.querySelectorAll(".mf-asg-row").length).toBe(4)
  const outside = [...document.querySelectorAll<HTMLElement>(".mf-asg *")]
    .filter(el => { const r = el.getBoundingClientRect(); return r.width > 0 && (r.left < -0.5 || r.right > 390.5) })
  expect(outside.map(el => `${el.tagName}.${el.getAttribute("class")}`)).toEqual([])
  expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(390)
  for (const b of document.querySelectorAll(".mf-asg button")) expect(b.getBoundingClientRect().height).toBeGreaterThanOrEqual(32)
  await page.screenshot({ element: document.querySelector(".mf") as HTMLElement, path: "../../.pc-shots/mine-390.png" })
})
