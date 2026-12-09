import { describe, it, expect, vi } from "vitest"
import { render, screen, fireEvent } from "@testing-library/react"
import { ForkUpdatesView, plainValue } from "./ForkUpdatesView"
import type { ForkUpdates } from "@/lib/api"

const base: ForkUpdates = { fork_id: 7, root_type: "hypothesis", root_id: 3, title: "Моя ветка", changed: [], added: [] }
const handlers = () => ({ onAccept: vi.fn(), onKeep: vi.fn(), onAdd: vi.fn(), onDismiss: vi.fn(), onBulk: vi.fn() })
const changed = (over: Record<string, unknown> = {}) => ({
  type: "hypothesis", id: 11, copy_id: 21, title: "Кофе и сон", closed: false,
  fields: [{ field: "name", mine: "Старое имя", theirs: "Новое имя" }], ...over,
})

describe("ForkUpdatesView", () => {
  it("shows both versions of a changed field with its label", () => {
    render(<ForkUpdatesView data={{ ...base, changed: [changed()] }} busy={null} error={null} {...handlers()} />)
    expect(screen.getByText("Название")).toBeTruthy()
    expect(screen.getByText("Старое имя")).toBeTruthy()
    expect(screen.getByText("Новое имя")).toBeTruthy()
  })

  it("passes the record to accept and keep", () => {
    const h = handlers()
    render(<ForkUpdatesView data={{ ...base, changed: [changed()] }} busy={null} error={null} {...h} />)
    fireEvent.click(screen.getByRole("button", { name: "Принять" }))
    fireEvent.click(screen.getByRole("button", { name: "Оставить мою" }))
    expect(h.onAccept).toHaveBeenCalledWith({ type: "hypothesis", id: 11 })
    expect(h.onKeep).toHaveBeenCalledWith({ type: "hypothesis", id: 11 })
  })

  it("does not offer to accept a closed prediction, only to keep", () => {
    const data = { ...base, changed: [changed({ type: "prediction", closed: true })] }
    render(<ForkUpdatesView data={data} busy={null} error={null} {...handlers()} />)
    expect(screen.queryByRole("button", { name: "Принять" })).toBeNull()
    expect(screen.getByRole("button", { name: "Оставить мою" })).toBeTruthy()
    expect(screen.getByText(/закрыт и заморожен/)).toBeTruthy()
  })

  it("adds or dismisses a new record", () => {
    const h = handlers()
    const data = { ...base, added: [{ type: "hypothesis", id: 31, title: "Новая гипотеза" }] }
    render(<ForkUpdatesView data={data} busy={null} error={null} {...h} />)
    fireEvent.click(screen.getByRole("button", { name: "Добавить в ветку" }))
    fireEvent.click(screen.getByRole("button", { name: "Не нужна" }))
    expect(h.onAdd).toHaveBeenCalledWith({ type: "hypothesis", id: 31 })
    expect(h.onDismiss).toHaveBeenCalledWith({ type: "hypothesis", id: 31 })
  })

  it("disables every button while an action runs", () => {
    render(<ForkUpdatesView data={{ ...base, changed: [changed()] }} busy="accept:hypothesis:11" error={null} {...handlers()} />)
    for (const b of screen.getAllByRole("button")) expect((b as HTMLButtonElement).disabled).toBe(true)
  })

  it("says so when nothing is left, and when only service data differs", () => {
    const { unmount } = render(<ForkUpdatesView data={base} busy={null} error={null} {...handlers()} />)
    expect(screen.getByText(/Все актуально/)).toBeTruthy()
    unmount()
    render(<ForkUpdatesView data={{ ...base, changed: [changed({ fields: [] })] }} busy={null} error={null} {...handlers()} />)
    expect(screen.getByText(/отличаются только служебные данные/)).toBeTruthy()
  })

  it("shows an error and strips markup from rich text", () => {
    expect(plainValue("<p>Привет <b>мир</b></p>")).toBe("Привет мир")
    expect(plainValue(null)).toBe(plainValue(""))
    render(<ForkUpdatesView data={base} busy={null} error="Не получилось" {...handlers()} />)
    expect(screen.getByRole("alert").textContent).toBe("Не получилось")
  })

  it("accepts the ticked records at once and skips a closed prediction, which can only be kept", () => {
    const h = handlers()
    const data = { ...base, changed: [changed(), changed({ id: 12, copy_id: 22, type: "prediction", closed: true })] }
    render(<ForkUpdatesView data={data} busy={null} error={null} {...h} />)
    expect(screen.queryByText(/Выбрано/)).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: "Отметить все" }))
    expect(screen.getByText("Выбрано: 2")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Принять выбранные" }))
    expect(h.onBulk).toHaveBeenCalledWith("accept", [{ type: "hypothesis", id: 11 }])
    fireEvent.click(screen.getByRole("button", { name: "Отметить все" }))
    fireEvent.click(screen.getByRole("button", { name: "Оставить мои" }))
    expect(h.onBulk).toHaveBeenLastCalledWith("keep", [{ type: "hypothesis", id: 11 }, { type: "prediction", id: 12 }])
  })

  it("ticks single records and clears the ticks after a bulk action", () => {
    const h = handlers()
    const data = { ...base, added: [{ type: "hypothesis", id: 31, title: "А" }, { type: "hypothesis", id: 32, title: "Б" }] }
    render(<ForkUpdatesView data={data} busy={null} error={null} {...h} />)
    fireEvent.click(screen.getAllByRole("checkbox")[1])
    expect(screen.getByText("Выбрано: 1")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Добавить выбранные" }))
    expect(h.onBulk).toHaveBeenCalledWith("add", [{ type: "hypothesis", id: 32 }])
    expect(screen.queryByText(/Выбрано/)).toBeNull()
    fireEvent.click(screen.getAllByRole("checkbox")[0])
    fireEvent.click(screen.getByRole("button", { name: "Не нужны" }))
    expect(h.onBulk).toHaveBeenLastCalledWith("dismiss", [{ type: "hypothesis", id: 31 }])
  })
})
