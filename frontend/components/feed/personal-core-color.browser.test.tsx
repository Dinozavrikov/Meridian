import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { FeedStyles } from "@/components/feed/feed-styles"
import { PersonalCoreButton } from "@/components/feed/PersonalCoreButton"

vi.hoisted(() => {
  const g = globalThis as unknown as { process?: unknown }
  g.process ??= { env: {} }
})
vi.mock("@/lib/api", () => ({ api: {} }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})

afterEach(cleanup)

it("paints an assigned star with the accent colour", () => {
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <div className="mf">
        <FeedStyles />
        <PersonalCoreButton entityType="observation" entityId={1} isPersonalCore hasLinks />
        <PersonalCoreButton entityType="observation" entityId={2} isPersonalCore={false} hasLinks />
      </div>
    </QueryClientProvider>,
  )
  const [on, off] = [...container.querySelectorAll("button")].map(b => getComputedStyle(b).color)
  expect(on).toBe("rgb(74, 144, 217)")
  expect(off).not.toBe(on)
})

it("turns the orbit of an assigned core and keeps compact icons in one column", () => {
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <div className="mf" style={{ width: 300 }}>
        <FeedStyles />
        {[true, false].map(on => (
          <div key={String(on)} style={{ display: "flex", justifyContent: "flex-end" }}>
            <PersonalCoreButton entityType="observation" entityId={on ? 1 : 2} isPersonalCore={on} hasLinks />
          </div>
        ))}
      </div>
    </QueryClientProvider>,
  )
  const buttons = [...container.querySelectorAll("button")]
  const satellites = buttons.map(b => b.querySelector(".mf-orbit-sat"))
  expect(satellites.every(Boolean)).toBe(true)
  const [on, off] = satellites.map(s => getComputedStyle(s as Element).transform)
  expect(on).not.toBe(off)
  const [a, b] = buttons.map(x => x.getBoundingClientRect())
  expect(Math.abs(a.width - b.width)).toBeLessThanOrEqual(1)
  const [i, j] = buttons.map(x => (x.querySelector("svg") as SVGElement).getBoundingClientRect())
  expect(Math.abs(i.right - j.right)).toBeLessThanOrEqual(1)
})
