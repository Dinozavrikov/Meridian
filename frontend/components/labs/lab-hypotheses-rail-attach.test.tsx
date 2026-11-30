// Боковая колонка гипотез: меню добавления видят и посторонние публичной лаборатории. Лабораторию они не передают:
// сервер отклоняет создание записи в лаборатории, где человек не состоит.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { LabHypothesesRail } from "@/components/labs/lab-hypotheses-rail"
import { api } from "@/lib/api"

const h = vi.hoisted(() => ({ labs: [] as { id: number }[] }))
vi.mock("@/lib/use-my-labs", () => ({ useMyLabs: () => ({ data: h.labs, isLoading: false }) }))
vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/i18n/useContentT", () => ({ useListContentTranslation: () => (_h: unknown, _f: string, fallback: unknown) => fallback }))
vi.mock("@/lib/store", () => {
  const state = { user: { id: 1, username: "me" }, locale: "ru" }
  return { useStore: (sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state) }
})
vi.mock("@/components/entities/entity-quick-add-menu", () => ({
  EntityQuickAddMenu: (p: { labId?: number | null }) => <div data-testid="menu" data-lab={p.labId ?? "none"} />,
}))
vi.mock("@/components/ui/ruler", () => ({ Ruler: () => null }))
vi.mock("@/components/ui/status-badge", () => ({ StatusBadge: () => null }))

async function menuLab() {
  vi.spyOn(api, "get").mockResolvedValue({ data: [{ id: 21, name: "H", description: "", status: "x", user_id: 2 }] } as never)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LabHypothesesRail parentType="task" parentId={9} allHyps={[]} focusedId={null} onFocus={vi.fn()} onPreview={vi.fn()}
        canEdit={false} canAddForecast labId={5} labName="L" />
    </QueryClientProvider>,
  )
  return (await screen.findByTestId("menu")).dataset.lab
}
beforeEach(() => { h.labs = [] })
afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe("lab of a record created from the hypotheses rail", () => {
  it("is passed for a member", async () => {
    h.labs = [{ id: 5 }]
    expect(await menuLab()).toBe("5")
  })
  it("is not passed for an outsider of a public lab", async () => {
    h.labs = [{ id: 8 }]
    expect(await menuLab()).toBe("none")
  })
})
