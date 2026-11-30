import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { EntityQuickAddMenu } from "@/components/entities/entity-quick-add-menu"

vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))
vi.mock("@/components/entities/quick-add-observation-modal", () => ({ QuickAddObservationModal: (p: { onCreated: () => void }) => <button data-testid="created" onClick={p.onCreated} /> }))
vi.mock("@/components/entities/quick-add-hypothesis-modal", () => ({ QuickAddHypothesisModal: () => null }))
vi.mock("@/components/entities/quick-add-worldview-modal", () => ({ QuickAddWorldviewModal: () => null }))
vi.mock("@/components/entities/quick-add-task-modal", () => ({ QuickAddTaskModal: () => null }))
vi.mock("@/components/entities/quick-add-question-modal", () => ({ QuickAddQuestionModal: () => null }))
vi.mock("@/components/entities/quick-add-prediction-link-modal", () => ({ QuickAddPredictionLinkModal: () => null }))
vi.mock("@/components/entities/add-forecast-modal", () => ({ AddForecastModal: () => null }))
afterEach(cleanup)

function mount(props: { triggerLabel?: string; defaultMode?: "create" | "link" }) {
  const qc = new QueryClient()
  qc.setQueryData(["feed", "x"], 1)
  render(<QueryClientProvider client={qc}><EntityQuickAddMenu entityType="observation" entityId={1} entityName="T" {...props} /></QueryClientProvider>)
  return qc
}

describe("quick add menu for linking", () => {
  it("opens in link mode under its own label", () => {
    mount({ triggerLabel: "Link it", defaultMode: "link" })
    const trigger = screen.getByRole("button", { name: /Link it/ })
    fireEvent.keyDown(trigger, { key: "Enter" })
    if (!screen.queryByText("quickAdd.linkExisting")) fireEvent.click(trigger)
    expect(screen.getByText("quickAdd.linkExisting").closest("button")?.getAttribute("aria-pressed")).toBe("true")
  })
  it("refreshes the feed after creating a related record", () => {
    const qc = mount({})
    fireEvent.click(screen.getByTestId("created"))
    expect(qc.getQueryState(["feed", "x"])?.isInvalidated).toBe(true)
  })
})
