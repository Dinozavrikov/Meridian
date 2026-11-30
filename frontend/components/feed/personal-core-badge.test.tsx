import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { PersonalCoreButton } from "@/components/feed/PersonalCoreButton"

vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
afterEach(cleanup)
const mount = (assigned: boolean) => render(
  <QueryClientProvider client={new QueryClient()}>
    <PersonalCoreButton entityType="observation" entityId={1} isPersonalCore={assigned} hasLinks />
  </QueryClientProvider>,
)

describe("compact core badge", () => {
  it("names an assigned core", () => {
    mount(true)
    expect(screen.queryByText("Центр", { exact: true })).not.toBeNull()
  })
  it("stays quiet for an ordinary record", () => {
    mount(false)
    expect(screen.queryByText("Центр", { exact: true })).toBeNull()
  })
})
