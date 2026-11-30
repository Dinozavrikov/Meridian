// Создание из лаборатории: три формы без выбора видимости, запись уходит в эту лабораторию.
// Иначе форма публичной лаборатории показывала «Лаборатория», а сервер сохранял запись публичной.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import type { ComponentType } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { QuickAddQuestionModal } from "@/components/entities/quick-add-question-modal"
import { QuickAddTaskModal } from "@/components/entities/quick-add-task-modal"
import { QuickAddWorldviewModal } from "@/components/entities/quick-add-worldview-modal"
import { questionApi, taskApi, wvApi } from "@/lib/api"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("@/lib/toast", () => ({ toast: vi.fn() }))
vi.mock("@/app/(app)/questions/page", () => ({ STATUSES: ["открыт"], PRIORITIES: ["средний"] }))
vi.mock("@/lib/use-my-labs", () => ({ useMyLabs: () => ({ data: [{ id: 5, name: "L", is_public: true }] }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/components/entities/rich-text-editor", () => ({ RichTextEditor: () => null }))
vi.mock("@/components/entities/entity-link-picker", () => ({ EntityLinkPicker: () => null, createLinksFor: vi.fn() }))

const S = STRINGS as Record<string, string>
afterEach(() => { cleanup(); vi.restoreAllMocks() })

type Props = {
  open: boolean; onClose: () => void; targetType: string; targetId: number; targetLabel: string; labId?: number | null
}
const forms: [string, ComponentType<Props>, { create: (body: never) => Promise<unknown> }][] = [
  ["task", QuickAddTaskModal, taskApi as never],
  ["question", QuickAddQuestionModal, questionApi as never],
  ["worldview", QuickAddWorldviewModal, wvApi as never],
]

function mount(Form: ComponentType<Props>, labId: number | null) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  const node = (id: number | null) => (
    <QueryClientProvider client={qc}>
      <Form open onClose={vi.fn()} targetType="hypothesis" targetId={3} targetLabel="H" labId={id} />
    </QueryClientProvider>
  )
  const view = render(node(labId))
  return (id: number | null) => view.rerender(node(id))
}
const privateChoice = () => screen.queryByRole("button", { name: S["visibility.private"] })
async function sentBody(api: { create: (body: never) => Promise<unknown> }) {
  const create = vi.spyOn(api, "create").mockResolvedValue({ id: 9 } as never)
  fireEvent.submit(document.querySelector("form")!)
  await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
  return create.mock.calls[0][0] as unknown as Record<string, unknown>
}

describe.each(forms)("quick add %s from a lab", (_name, Form, api) => {
  it("locks the new record to the lab and says it will be public", async () => {
    mount(Form, 5)
    expect(screen.queryByTestId("lab-locked-note")?.textContent).toBe(S["forms.lockedToLab.public"])
    expect(privateChoice()).toBeNull()
    expect(await sentBody(api)).toMatchObject({ visibility: "lab", lab_id: 5 })
  })

  it("keeps the lab when it arrives after mount", async () => {
    const setLab = mount(Form, null)
    setLab(5)
    expect(await sentBody(api)).toMatchObject({ visibility: "lab", lab_id: 5 })
  })

  it("keeps the visibility choice outside a lab", async () => {
    mount(Form, null)
    expect(privateChoice()).not.toBeNull()
    expect(screen.queryByTestId("lab-locked-note")).toBeNull()
    expect(await sentBody(api)).toMatchObject({ visibility: "private", lab_id: null })
  })
})
