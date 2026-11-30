import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { ComponentProps } from "react"
import { PersonalCoreButton } from "@/components/feed/PersonalCoreButton"

vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})

function mount(over: Partial<ComponentProps<typeof PersonalCoreButton>>) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <PersonalCoreButton entityType="observation" entityId={7} isPersonalCore={false} hasLinks variant="full" {...over} />
    </QueryClientProvider>,
  )
}
const icon = (name: string) => screen.getByRole("button", { name }).querySelector("svg") as SVGElement
afterEach(cleanup)

describe("personal core button states", () => {
  it("keeps a real icon size for an assignment without links", () => {
    mount({ isPersonalCore: true, hasLinks: false })
    expect(icon("Разобрать сборку").getAttribute("width")).toBe("18")
  })
})
