import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen, fireEvent, act } from "@testing-library/react"
import { STRINGS } from "@/lib/i18n/strings"
import DangerZonePage from "@/app/(app)/settings/danger/page"
import { authApi } from "@/lib/api"

vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, vars?: Record<string, string | number>) =>
      Object.entries(vars ?? {}).reduce((acc, [k, v]) => acc.replaceAll(`{${k}}`, String(v)), STRINGS[key] ?? key),
  }
})
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock("@/lib/store", () => ({ useStore: () => ({ setUser: vi.fn() }) }))
vi.mock("@/components/settings/settings-section", async () => {
  const React = await vi.importActual<typeof import("react")>("react")
  return { SettingsSection: ({ children }: { children: unknown }) => React.createElement("div", null, children as never) }
})
vi.mock("@/lib/i18n/useDynamicT", () => ({
  useDynamicT: vi.fn(() => ({ dt: vi.fn((text: string) => text) })),
}))
vi.mock("@/lib/api", () => ({
  authApi: { deleteAccount: vi.fn() },
}))

const S = STRINGS as Record<string, string>
const deleteAccount = vi.mocked(authApi.deleteAccount)

const openModal = () => {
  fireEvent.click(screen.getByRole("button", { name: S["settings.danger.deleteForever"] }))
}
const fillPassword = (password = "pass12345") => {
  fireEvent.change(screen.getByPlaceholderText(S["settings.danger.passwordPlaceholder"]), { target: { value: password } })
}
const submit = () => {
  fireEvent.click(screen.getByRole("button", { name: S["settings.danger.deletePermanently"] }))
}

beforeEach(() => {
  vi.clearAllMocks()
  deleteAccount.mockRejectedValue({
    response: { data: { detail: "Нельзя удалить аккаунт: вы владелец лаборатории с другими участниками." } },
  })
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe("удаление аккаунта", () => {
  it("в окне подтверждения сказано, что копии в снимках лабораторий останутся", () => {
    render(<DangerZonePage />)
    expect(screen.queryByText(S["settings.danger.snapshotsNote"])).toBeNull()      // до открытия окна его нет
    fireEvent.click(screen.getByRole("button", { name: S["settings.danger.deleteForever"] }))
    expect(screen.getByText(S["settings.danger.snapshotsNote"])).toBeTruthy()
    expect(S["settings.danger.snapshotsNote"]).toContain("снимк")
  })

  it("409 со строковым detail показывает причину отказа в окне", async () => {
    render(<DangerZonePage />)
    openModal()
    fillPassword()
    act(() => submit())
    await act(async () => { await new Promise(r => setTimeout(r, 0)) })
    expect(screen.getByText("Нельзя удалить аккаунт: вы владелец лаборатории с другими участниками.")).toBeTruthy()
  })

  it("не-строка detail показывает общую фразу settings.danger.deleteError", async () => {
    deleteAccount.mockRejectedValueOnce({
      response: { data: { detail: [{ msg: "Value error, bad" }] } },
    })
    render(<DangerZonePage />)
    openModal()
    fillPassword()
    act(() => submit())
    await act(async () => { await new Promise(r => setTimeout(r, 0)) })
    expect(screen.getByText(S["settings.danger.deleteError"])).toBeTruthy()
  })
})
