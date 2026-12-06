import { describe, it, expect } from "vitest"
import { useState } from "react"
import { render, screen, fireEvent } from "@testing-library/react"
import { VisibilityPicker } from "@/components/entities/visibility-picker"
import { VisibilitySelect } from "@/components/ui/visibility-select"
import { STRINGS } from "@/lib/i18n/strings"

const S = STRINGS as Record<string, string>
const NOTE = S["visibility.publicTerms"]

function PickerHost() {
  const [v, setV] = useState("private")
  const [lab, setLab] = useState<number | null>(null)
  return <VisibilityPicker value={v} onChange={setV} labId={lab} onLabChange={setLab} labs={[]} accent="#1ABC9C" />
}
function SelectHost() {
  const [v, setV] = useState("private")
  return <VisibilitySelect value={v} onChange={setV} />
}

describe.each([["VisibilityPicker", PickerHost], ["VisibilitySelect", SelectHost]])("%s", (_name, Host) => {
  it("предупреждает про CC BY-SA только пока выбрано публичное", () => {
    render(<Host />)
    expect(screen.queryByText(NOTE)).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: S["visibility.public"] }))
    expect(screen.getByText(NOTE)).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: S["visibility.private"] }))
    expect(screen.queryByText(NOTE)).toBeNull()
  })
})
