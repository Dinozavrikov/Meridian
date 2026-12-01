// Реальный Chromium: выбор типа в меню карточки ленты закрывает меню и открывает пригодное окно поиска.
import type { ComponentProps } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { page, userEvent } from "vitest/browser"
import "@/app/globals.css"
import { FeedStyles } from "@/components/feed/feed-styles"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import type { FeedGroup } from "@/lib/feed-groups"
import { AddRelatedButton } from "@/components/entities/add-related-button"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { __esModule: true, default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/feed", useSearchParams: () => new URLSearchParams() }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<Record<string, unknown>>("@/lib/api")),
  authApi: { me: () => new Promise(() => {}) },
  api: { get: () => new Promise(() => {}), post: () => new Promise(() => {}), put: () => new Promise(() => {}), delete: () => new Promise(() => {}) },
}))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me", id: 1 }, locale: "ru" }) }))
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "Гипотеза", prediction: "Прогноз" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({
  useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: vi.fn() }),
  useTranslatedField: () => "", useListContentTranslation: () => [],
}))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s, useDynamicT: (s: string) => s }))
vi.mock("@/components/ui/avatar", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/components/ui/avatar")), Avatar: () => null }))
afterEach(cleanup)

const group = {
  key: "prediction:7",
  core: { id: 7, entity_id: 7, type: "prediction", title: "Прогноз без связей", preview: "текст", author_username: "me",
    author_display: "Я", author_avatar_url: null, visibility: "public", created_at: "2026-11-06T10:00:00Z", comment_count: 0, note_count: 0, notes: [], status: "не проверен", is_personal_core: false, has_links: false },
  members: [], internal: [], outside: [], activity: "2026-11-06T10:00:00Z", size: 1, topics: [], mine: false, has_auto_card: false,
} as unknown as FeedGroup

const byText = (sel: string, re: RegExp) => [...document.querySelectorAll<HTMLElement>(sel)].find(el => re.test(el.textContent ?? ""))
const searchInput = () => document.querySelector<HTMLInputElement>('input[placeholder]')

it.each([390, 1280])("closes the menu and leaves a usable search field at %i px", async width => {
  await page.viewport(width, 900)
  render(<QueryClientProvider client={new QueryClient()}><div className="mf"><FeedStyles /><FeedGroupCard group={group} /></div></QueryClientProvider>)
  const trigger = byText("article button", /Связать/)!
  await userEvent.click(trigger)
  await expect.poll(() => document.querySelector('[role="menu"]')).not.toBeNull()
  await userEvent.click(byText('[role="menuitem"]', /Гипотеза/)!)

  await expect.poll(() => document.querySelector('[role="menu"]'), { timeout: 1000 }).toBeNull()
  await expect.poll(searchInput, { timeout: 1000 }).not.toBeNull()
  // фокус должен остаться в поле: ждем дольше, чем идут возврат фокуса и анимации меню
  await new Promise(r => setTimeout(r, 400))
  const input = searchInput()!
  const r = input.getBoundingClientRect()
  expect(r.width).toBeGreaterThan(100)
  expect(r.left).toBeGreaterThanOrEqual(0)
  expect(r.right).toBeLessThanOrEqual(width)
  expect(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2), "поле ничем не перекрыто").toBe(input)
  expect(document.activeElement, "поле в фокусе").toBe(input)
  expect(getComputedStyle(document.body).pointerEvents).not.toBe("none")
  await userEvent.keyboard("абв")
  expect(input.value).toBe("абв")
})

const mountCard = () => render(<QueryClientProvider client={new QueryClient()}><div className="mf"><FeedStyles /><FeedGroupCard group={group} /></div></QueryClientProvider>)

it("keyboard selection also ends in the search field", async () => {
  await page.viewport(1280, 900)
  mountCard()
  byText("article button", /Связать/)!.focus()
  await userEvent.keyboard("{Enter}")
  await expect.poll(() => document.querySelector('[role="menu"]')).not.toBeNull()
  byText('[role="menuitem"]', /Гипотеза/)!.focus()
  await userEvent.keyboard("{Enter}")
  await expect.poll(() => document.querySelector('[role="menu"]')).toBeNull()
  await new Promise(r => setTimeout(r, 400))
  expect(document.activeElement).toBe(searchInput())
})

it("Escape returns focus to the menu button", async () => {
  await page.viewport(1280, 900)
  mountCard()
  const trigger = byText("article button", /Связать/)!
  await userEvent.click(trigger)
  await expect.poll(() => document.querySelector('[role="menu"]')).not.toBeNull()
  await userEvent.keyboard("{Escape}")
  await expect.poll(() => document.querySelector('[role="menu"]')).toBeNull()
  await expect.poll(() => document.activeElement).toBe(trigger)
})

it.each([["create", 0], ["link", 1]] as const)("the other menu on the same wrapper closes and runs the %s action once", async (_name, index) => {
  const actions = [vi.fn(), vi.fn()]
  render(<AddRelatedButton triggerLabel="Добавить" createLabel="Создать" linkLabel="Привязать" onCreateSelect={actions[0]} onLinkSelect={actions[1]} />)
  await userEvent.click(document.querySelector("button")!)
  await expect.poll(() => document.querySelectorAll('[role="menuitem"]').length).toBe(2)
  await userEvent.click(document.querySelectorAll<HTMLElement>('[role="menuitem"]')[index])
  await expect.poll(() => actions[index].mock.calls.length).toBe(1)
  expect(actions[1 - index]).not.toHaveBeenCalled()
  expect(document.querySelector('[role="menu"]')).toBeNull()
})
