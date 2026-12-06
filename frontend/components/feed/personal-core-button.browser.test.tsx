// Реальный Chromium: раскладка переделанной кнопки личного ядра — ширина 390 и 1280,
// настоящие стили ленты (feed-styles), цель нажатия, отсутствие горизонтального переполнения.
import { describe, it, expect, afterEach, vi } from "vitest"
import { page } from "vitest/browser"
import { render, cleanup } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ComponentProps } from "react"
import "@/app/globals.css"
import { FeedStyles } from "@/components/feed/feed-styles"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import type { FeedGroup, FeedItem } from "@/lib/feed-groups"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { __esModule: true, default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<Record<string, unknown>>("@/lib/api")
  return { ...actual, authApi: { me: () => new Promise(() => {}) } }
})
vi.mock("@/lib/maturity-model", () => ({
  useMaturityModel: () => ({ data: {
    levels: { min: 0, max: 4, base_thresholds: [] },
    prediction: { confidence_floor_pct: 1, confidence_ceil_pct: 99, default_confidence: 50 },
  } }),
  fmtNumber: (n: number) => String(n),
}))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: { user: { username: string; id: number } }) => unknown) => sel({ user: { username: "me", id: 1 } }) }))
vi.mock("@/lib/i18n/useTypeRu", () => ({
  useTypeRu: () => ({ hypothesis: "Гипотеза", observation: "Наблюдение", prediction: "Прогноз", question: "Вопрос", task: "Задача", worldview: "Убеждение" }),
}))
vi.mock("@/lib/i18n/useContentT", () => ({
  useContentT: () => ({ ct: (_a: string, _b: number, _c: string, fb: string) => fb, ensure: vi.fn() }),
  useTranslatedField: () => "",
  useListContentTranslation: () => [],
}))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/confirm", () => ({ askConfirm: vi.fn(), askConfirmText: vi.fn() }))
vi.mock("@/lib/toast", () => ({ toast: vi.fn() }))
vi.mock("@/components/ui/avatar", async () => {
  const React = await import("react")
  return { Avatar: (p: { size?: number }) => React.createElement("span", { "data-testid": "avatar", "data-size": String(p.size) }) }
})
vi.mock("@/components/entities/entity-quick-add-menu", () => ({ EntityQuickAddMenu: () => null }))
vi.mock("@/components/entities/link-modal", () => ({ LinkModal: () => null }))
vi.mock("@/components/feed/repost-quote", () => ({ RepostQuote: () => null }))
vi.mock("@/components/feed/maturation-stepper", () => ({ MaturationStepper: () => null }))
vi.mock("@/components/feed/verify-track", () => ({ VerifyTrack: () => null }))
vi.mock("@/components/feed/repost-modal", async () => {
  const React = await import("react")
  return { RepostModal: () => React.createElement("div", { "data-testid": "repost-modal" }) }
})

const item = (type: string, id: number, over: Record<string, unknown> = {}) => ({
  id, entity_id: id, type, title: `${type}-${id}`, preview: `текст ${id}`, author_username: "other",
  author_display: "Другой", author_avatar_url: null, visibility: "public", created_at: "2026-11-06T10:00:00Z",
  comment_count: 0, note_count: 0, notes: [], status: null, ...over,
}) as unknown as FeedItem

// У участников карточки has_links всегда true (реалистичная фикстура).
const threeMembers: FeedGroup = {
  key: "hypothesis:1", core: { ...item("hypothesis", 1), is_personal_core: false, has_links: true },
  members: [
    { item: { ...item("observation", 10), is_personal_core: true, has_links: true }, relation: "связано" },
    { item: { ...item("observation", 11), is_personal_core: false, has_links: true }, relation: "опровергает" },
    { item: { ...item("observation", 12), is_personal_core: false, has_links: true }, relation: "связано" },
  ],
  internal: [], outside: [], activity: "2026-11-06T10:00:00Z", size: 4, topics: [],
} as unknown as FeedGroup

// Одиночная запись без связей — отдельный случай: пояснение вместо кнопки.
const singleRecord: FeedGroup = {
  key: "hypothesis:2", core: { ...item("hypothesis", 2), is_personal_core: false, has_links: false },
  members: [], internal: [], outside: [], activity: "2026-11-06T10:00:00Z", size: 1, topics: [],
} as unknown as FeedGroup

function settled() {
  return new Promise(r => setTimeout(r, 100))
}

function memberButtons() {
  return [...document.querySelectorAll<HTMLElement>('[data-testid="feed-member"]')].map(el => {
    // .mf-member — родитель ссылки, тянется на всю ширину колонки списка
    const row = el.parentElement!
    const button = row.querySelector<HTMLElement>("button.mf-core-compact") ?? null
    return { row, button }
  })
}

function checkStarAtColumnRight(row: HTMLElement, button: HTMLElement) {
  const rr = row.getBoundingClientRect()
  const br = button.getBoundingClientRect()
  // звезда у правого края колонки списка (отклонение не более 4 px)
  expect(rr.right - br.right).toBeLessThanOrEqual(4)
  // по вертикали — на одной линии со строкой участника
  expect(Math.abs((br.top + br.height / 2) - (rr.top + rr.height / 2))).toBeLessThanOrEqual(4)
  // цель нажатия на касании не меньше 40x40
  expect(br.width).toBeGreaterThanOrEqual(40)
  expect(br.height).toBeGreaterThanOrEqual(40)
}

function starsAligned(buttons: HTMLElement[]) {
  const rights = buttons.map(b => b.getBoundingClientRect().right)
  expect(Math.max(...rights) - Math.min(...rights)).toBeLessThanOrEqual(4)
}

function checkFullButtonLine(button: HTMLElement) {
  const icon: Element = button.querySelector("svg")!
  const label: Element = button.querySelector(".mf-core-label")!
  const ir = icon.getBoundingClientRect()
  const lr = label.getBoundingClientRect()
  // иконка и подпись на одной линии (вертикальные центры совпадают)
  expect(Math.abs((ir.top + ir.height / 2) - (lr.top + lr.height / 2))).toBeLessThanOrEqual(1.5)
}

function noHorizontalOverflow() {
  expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth)
}

function checkCardComputedStyles() {
  const card = document.querySelector(".mf-card")
  expect(card, "карточка должна рендериться с настоящими стилями ленты").not.toBeNull()
  const cs = window.getComputedStyle(card as Element)
  // рамка и фон берутся из переменных --mf-* (определяются в .mf через FeedStyles)
  expect(cs.borderColor).not.toBe("transparent")
  expect(cs.borderWidth).not.toBe("0px")
  expect(cs.backgroundColor).not.toBe("rgba(0, 0, 0, 0)")
  expect(cs.backgroundColor).not.toBe("transparent")
}

function pointerMode() {
  // измерение типа указателя: даже в безголовом Chromium это "fine" (мышь),
  // поэтому 40x40 — требование к стилю, а не артефакт эмуляции касания
  return window.matchMedia("(pointer: coarse)").matches ? "coarse" : "fine"
}

afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe.each([390, 1280])("кнопка личного ядра при ширине %i", width => {
  it("карточка с тремя участниками: звезда справа в строке, полная кнопка в подвале, без переполнения", async () => {
    await page.viewport(width, 800)
    expect(["fine", "coarse"]).toContain(pointerMode())
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    // .mf — корень токенов ленты (--mf-*), без него цвета и рамки карточки не применяются
    render(<QueryClientProvider client={qc}><div className="mf"><FeedStyles /><FeedGroupCard group={threeMembers} full /></div></QueryClientProvider>)
    await settled()

    const members = memberButtons()
    expect(members).toHaveLength(3)
    const buttons: HTMLElement[] = []
    for (const { row, button } of members) {
      expect(button, `кнопка ядра у участника`).not.toBeNull()
      checkStarAtColumnRight(row, button!)
      buttons.push(button!)
    }
    starsAligned(buttons)
    expect(document.querySelectorAll("button.mf-core-compact")).toHaveLength(3)

    const fulls = document.querySelectorAll("button.mf-core-full")
    expect(fulls.length).toBe(1)
    checkFullButtonLine(fulls[0] as HTMLElement)

    checkCardComputedStyles()
    noHorizontalOverflow()
    await page.screenshot({ path: `../../.pc-shots/card-three-members-${width}.png` })
  })

  it("одиночная запись без связей: пояснение вместо кнопки ядра, без участников", async () => {
    await page.viewport(width, 800)
    expect(["fine", "coarse"]).toContain(pointerMode())
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={qc}><div className="mf"><FeedStyles /><FeedGroupCard group={singleRecord} full /></div></QueryClientProvider>)
    await settled()

    expect(document.querySelectorAll('[data-testid="feed-member"]')).toHaveLength(0)
    expect(document.querySelectorAll("button.mf-core-compact")).toHaveLength(0)
    expect(document.querySelectorAll("button.mf-core-full")).toHaveLength(0)

    const hint = document.querySelector(".mf-core-hint")
    expect(hint, "пояснение об отсутствии связей").not.toBeNull()
    expect(hint!.textContent).toContain("связанных записей")

    checkCardComputedStyles()
    noHorizontalOverflow()
    await page.screenshot({ path: `../../.pc-shots/single-record-${width}.png` })
  })
})
