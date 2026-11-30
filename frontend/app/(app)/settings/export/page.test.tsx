// Подсказка в настройках перечисляет ровно то, что входит в выгрузку: из общего списка, а не вручную.
import { render, screen } from "@testing-library/react"
import type { ReactNode } from "react"
import { describe, expect, it, vi } from "vitest"
import ExportSettingsPage from "./page"
import { EXPORT_KEYS } from "@/lib/docs"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("@/lib/i18n/useT", () => ({
  useT: () => (key: string, vars?: { items?: string }) => (vars?.items ? `${key}|${vars.items}` : key),
}))
vi.mock("@/components/settings/settings-section", () => ({
  SettingsSection: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}))
vi.mock("@/lib/api", () => ({ exportApi: { download: vi.fn() } }))

describe("настройки: экспорт данных", () => {
  it("перечисляет весь состав выгрузки, включая сборки ленты", () => {
    render(<ExportSettingsPage />)
    const hint = screen.getByText(/^settings\.export\.contentsHint/).textContent ?? ""
    const expected = EXPORT_KEYS.map(k => `docsPage.export.item.${k}`).join(", ")
    expect(hint).toContain("docsPage.export.item.hypotheses")
    expect(hint).toBe(`settings.export.contentsHint|${expected}`)
    expect(EXPORT_KEYS).toContain("feed_assemblies")
    expect(STRINGS["settings.export.contentsHint"]).toContain("{items}")
  })
})
