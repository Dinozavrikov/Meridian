// Видимость копии репоста и пре-проверка обреченного действия — то же правило,
// что у форм создания (LabLockedNote / useLabEntityVisibility, строки forms.lockedToLab.*),
// плюс причина отказа и сохранение ввода при ошибке сервера.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen, fireEvent, cleanup } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ReactElement } from "react"
import { STRINGS } from "@/lib/i18n/strings"
import { RepostModal } from "@/components/feed/repost-modal"
import { CommentRepostModal } from "@/components/discussion/comment-repost-modal"
import { feedApi } from "@/lib/api"

interface LabFixture { id: number; is_public?: boolean; name?: string }
const { labsState } = vi.hoisted(() => ({
  labsState: { data: [] as LabFixture[], isSuccess: false, isError: false, isPending: false }
}))
vi.mock("@/lib/use-my-labs", () => ({
  useMyLabs: () => ({ data: labsState.data, isSuccess: labsState.isSuccess, isError: labsState.isError, isPending: labsState.isPending })
}))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => STRINGS[key] ?? key }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({
  useTypeRu: () => ({ observation: "Наблюдение", hypothesis: "Гипотеза", prediction: "Прогноз" }),
}))

const S = STRINGS as Record<string, string>
beforeEach(() => { labsState.data = []; labsState.isSuccess = false; labsState.isError = false; labsState.isPending = false })
afterEach(() => { vi.restoreAllMocks(); cleanup() })

const wrap = (node: ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>)

const repost = (props: Record<string, unknown> = {}) => <RepostModal sourceType="observation" sourceId={1} sourceTitle="Заголовок" sourceVisibility="public" sourceOwnedByViewer={true} onClose={vi.fn()} {...props} />
const commentRepost = <CommentRepostModal commentId={1} content="текст комментария" authorName="Автор" onClose={vi.fn()} />

function switchToLab() {
  fireEvent.click(screen.getByText("В лабораторию"))
}

function selectLab(id: number) {
  fireEvent.change(screen.getByRole("combobox"), { target: { value: String(id) } })
}

function submitButton() {
  return screen.getByRole("button", { name: /Репостнуть/ }) as HTMLButtonElement
}

function textarea() {
  return screen.getByRole("textbox") as HTMLTextAreaElement
}

describe("репост записи: превью видимости лаборатории", () => {
  it("лично — заметки о видимости нет", () => {
    wrap(repost())
    expect(screen.queryByTestId("lab-locked-note")).toBeNull()
  })
  it("публичная лаборатория — запись будет видна всем", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    wrap(repost())
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab.public"])
  })
  it("закрытая лаборатория — только участникам", () => {
    labsState.data = [{ id: 5, is_public: false, name: "Закрытая" }]
    wrap(repost())
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab.lab"])
  })
  it("публичность неизвестна — нейтральный текст", () => {
    labsState.data = [{ id: 5, name: "Без признака" }]
    wrap(repost())
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab"])
  })
})

describe("репост комментария: превью видимости лаборатории", () => {
  it("лично — заметки о видимости нет", () => {
    wrap(commentRepost)
    expect(screen.queryByTestId("lab-locked-note")).toBeNull()
  })
  it("публичная лаборатория — запись будет видна всем", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    wrap(commentRepost)
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab.public"])
  })
  it("закрытая лаборатория — только участникам", () => {
    labsState.data = [{ id: 5, is_public: false, name: "Закрытая" }]
    wrap(commentRepost)
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab.lab"])
  })
  it("публичность неизвестна — нейтральный текст", () => {
    labsState.data = [{ id: 5, name: "Без признака" }]
    wrap(commentRepost)
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab"])
  })
})

describe("репост записи: пре-проверка обреченного действия", () => {
  it("публичная лаба + непубличный не свой источник — причина отказа, нет LabLockedNote, кнопка disabled", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    wrap(repost({ sourceVisibility: "lab", sourceOwnedByViewer: false }))
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("repost-reject-reason").textContent).toBe(S["repostModal.reasonCannotPublicLab"])
    expect(screen.queryByTestId("lab-locked-note")).toBeNull()
    expect(submitButton().disabled).toBe(true)
  })
  it("публичная лаба + свой/публичный источник — LabLockedNote.public, кнопка активна", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    wrap(repost({ sourceVisibility: "public", sourceOwnedByViewer: false }))
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("lab-locked-note").textContent).toBe(S["forms.lockedToLab.public"])
    expect(submitButton().disabled).toBe(false)
  })
  it("лаба не в списке моих — причина reasonNotMember", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    labsState.isSuccess = true
    wrap(repost())
    switchToLab()
    selectLab(99)
    expect(screen.getByTestId("repost-reject-reason").textContent).toBe(S["repostModal.reasonNotMember"])
    expect(screen.queryByTestId("lab-locked-note")).toBeNull()
    expect(submitButton().disabled).toBe(true)
  })
})

describe("репост записи: ошибка сервера не сбрасывает ввод", () => {
  it("показывает detail сервера и сохраняет текст комментария", async () => {
    const spy = vi.spyOn(feedApi, "repost").mockRejectedValue({ response: { data: { detail: "серверная ошибка" } } })
    try {
      wrap(repost())
      fireEvent.change(textarea(), { target: { value: "мой комментарий" } })
      fireEvent.click(submitButton())
      await screen.findByTestId("repost-server-error")
      expect(screen.getByTestId("repost-server-error").textContent).toContain("серверная ошибка")
      expect(textarea().value).toBe("мой комментарий")
    } finally {
      spy.mockRestore()
    }
  })
})

describe("репост записи: переключение назначения не ломает порядок хуков", () => {
  it("лично → лаборатория → лично без ошибок и без сброса ввода", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    wrap(repost({ sourceVisibility: "lab", sourceOwnedByViewer: false }))
    fireEvent.change(textarea(), { target: { value: "сохрани меня" } })
    switchToLab()
    selectLab(5)
    expect(screen.getByTestId("repost-reject-reason").textContent).toBe(S["repostModal.reasonCannotPublicLab"])
    // обратно в личное — причина пропадает, кнопка активна
    fireEvent.click(screen.getByText(S["destinationPicker.personal"]))
    expect(screen.queryByTestId("repost-reject-reason")).toBeNull()
    expect(submitButton().disabled).toBe(false)
    expect(textarea().value).toBe("сохрани меня")
  })
})

describe("репост записи: состояние загрузки списка лаб", () => {
  it("пока список перезагружается — не блокирует и не пишет «не участник»", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Открытая" }]
    labsState.isSuccess = true
    wrap(repost())
    switchToLab()
    selectLab(5)
    // список пропал на время запроса: выбранная лаба осталась в состоянии окна, в списке ее нет
    labsState.data = []
    labsState.isSuccess = false
    labsState.isPending = true
    fireEvent.change(textarea(), { target: { value: "x" } })
    expect(screen.queryByTestId("repost-reject-reason")).toBeNull()
    expect(submitButton().disabled).toBe(false)
  })
})

describe("репост записи: ошибка сервера с нестроковым detail", () => {
  it("422 с массивом detail не роняет окно, показывает общий текст", async () => {
    const spy = vi.spyOn(feedApi, "repost").mockRejectedValue({ response: { data: { detail: [{ msg: "поле неверно" }] } } })
    try {
      wrap(repost())
      fireEvent.click(submitButton())
      await screen.findByTestId("repost-server-error")
      expect(screen.getByTestId("repost-server-error").textContent).toContain(S["repostModal.serverErrorGeneric"])
      expect(textarea().value).toBe("")
    } finally {
      spy.mockRestore()
    }
  })
})

describe("репост: нет ошибки сервера до первого нажатия", () => {
  it("модал записи не показывает repost-server-error изначально", () => {
    wrap(repost())
    expect(screen.queryByTestId("repost-server-error")).toBeNull()
  })
  it("модал комментария не показывает repost-server-error изначально", () => {
    wrap(commentRepost)
    expect(screen.queryByTestId("repost-server-error")).toBeNull()
  })
})

describe("репост: ошибка загрузки списка лаб не блокирует", () => {
  it("запись: список в ошибке — кнопка активна и нет причины отказа", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Лаба" }]
    labsState.isSuccess = true
    wrap(repost({ sourceVisibility: "public", sourceOwnedByViewer: false }))
    switchToLab()
    selectLab(5)
    labsState.data = []
    labsState.isSuccess = false
    labsState.isError = true
    fireEvent.change(textarea(), { target: { value: "x" } })
    expect(screen.queryByTestId("repost-reject-reason")).toBeNull()
    expect(submitButton().disabled).toBe(false)
  })
  it("комментарий: список в ошибке — нет причины отказа", () => {
    labsState.data = [{ id: 5, is_public: true, name: "Лаба" }]
    labsState.isSuccess = true
    wrap(commentRepost)
    switchToLab()
    selectLab(5)
    labsState.data = []
    labsState.isSuccess = false
    labsState.isError = true
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "x" } })
    expect(screen.queryByTestId("repost-reject-reason")).toBeNull()
  })
})
