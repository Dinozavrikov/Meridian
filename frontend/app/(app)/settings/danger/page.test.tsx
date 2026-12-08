import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import DangerZonePage from "@/app/(app)/settings/danger/page"
import { authApi } from "@/lib/api"
import { useStore } from "@/lib/store"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }))

const S = STRINGS as Record<string, string>
const IMPACT = { public_records: 3, own_labs: 1, branches_by_others: 2, archived_comments: 0 }

function open() {
  render(<DangerZonePage />)
  fireEvent.click(screen.getByRole("button", { name: S["settings.danger.deleteForever"] }))
}

beforeEach(() => { useStore.setState({ user: { id: 1, username: "me" } as never, locale: "ru" }) })

describe("удаление аккаунта: что станет с содержимым", () => {
  it("до ввода пароля говорит, что будет с ветками других людей и сколько публичного уйдет", async () => {
    vi.spyOn(authApi, "deletionImpact").mockResolvedValue(IMPACT)
    open()
    expect(await screen.findByText(/Веток, которые другие люди сделали из ваших записей: 2/)).toBeTruthy()
    expect(screen.getByText(/Из них публичных записей: 3/)).toBeTruthy()
    expect(screen.queryByText(/пустыми заглушками/)).toBeNull()
  })

  it("если ветвлений и комментариев нет, лишнего не говорит", async () => {
    vi.spyOn(authApi, "deletionImpact").mockResolvedValue({ public_records: 0, own_labs: 0, branches_by_others: 0, archived_comments: 0 })
    open()
    expect(await screen.findByText(S["settings.danger.impact.own"])).toBeTruthy()
    expect(screen.queryByText(/Веток, которые/)).toBeNull()
    expect(screen.queryByText(/Из них публичных/)).toBeNull()
  })

  it("называет комментарии, которые станут заглушками", async () => {
    vi.spyOn(authApi, "deletionImpact").mockResolvedValue({ ...IMPACT, archived_comments: 4 })
    open()
    expect(await screen.findByText(/станут пустыми заглушками: 4/)).toBeTruthy()
  })

  it("если числа не загрузились, удалить аккаунт все равно можно", async () => {
    const spy = vi.spyOn(authApi, "deletionImpact").mockRejectedValue(new Error("down"))
    open()
    await waitFor(() => expect(spy).toHaveBeenCalled())
    fireEvent.change(screen.getByPlaceholderText(S["settings.danger.passwordPlaceholder"]), { target: { value: "x" } })
    const btn = screen.getByRole("button", { name: S["settings.danger.deletePermanently"] }) as HTMLButtonElement
    expect(btn.disabled).toBe(false)
    expect(screen.queryByTestId("delete-impact")).toBeNull()
  })
})
