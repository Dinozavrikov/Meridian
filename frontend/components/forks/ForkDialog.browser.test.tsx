// Реальный Chromium, 390 px: при длинном списке кнопки остаются на экране.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { page } from "vitest/browser"
import "@/app/globals.css"
import { ForkDialog } from "@/components/forks/ForkDialog"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }))
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<Record<string, unknown>>("@/lib/api")),
  forksApi: {
    preview: async () => Array.from({ length: 40 }, (_, i) => ({ type: "observation", id: i + 2, title: "ОченьДлинноеНазваниеБезПробелов".repeat(4) })),
    estimate: async () => ({ records: 41, max_records: 300, files: 0, bytes: 0, max_bytes: 1000, fits: true }),
  },
}))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "Наблюдение", hypothesis: "Гипотеза" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" }, locale: "ru" }) }))
afterEach(cleanup)

it("keeps the buttons on screen at 390 px with a long list", async () => {
  await page.viewport(390, 700)
  render(<QueryClientProvider client={new QueryClient()}><ForkDialog entityType="hypothesis" entityId={1} sourceTitle="Кофе" open onClose={() => {}} /></QueryClientProvider>)
  const more = await screen.findByRole("button", { name: "Показать еще 35" })
  more.click()
  const button = screen.getByRole("button", { name: "Создать ветку" }) as HTMLButtonElement
  await expect.poll(() => button.disabled, { timeout: 3000 }).toBe(false)
  await expect.poll(() => button.getBoundingClientRect().bottom, { timeout: 3000 }).toBeLessThanOrEqual(700)
  const r = button.getBoundingClientRect()
  expect(r.left).toBeGreaterThanOrEqual(0)
  expect(r.right).toBeLessThanOrEqual(390)
  expect(getComputedStyle(screen.getByRole("dialog")).backgroundColor).toBe("rgb(17, 20, 32)")
  await expect.poll(() => getComputedStyle(button).backgroundColor).toBe("rgb(77, 207, 166)")
  const list = screen.getByTestId("fork-list")
  expect(list.scrollHeight).toBeGreaterThan(list.clientHeight)
})
