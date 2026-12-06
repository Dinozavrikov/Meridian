import { describe, it, expect } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"

// Файл, который сам рисует выбор видимости (getVisibilityOptions и visibility: v), обязан показывать
// <PublicTermsNote>: публичное значит CC BY-SA, и человек должен узнать об этом до сохранения.
// Общие VisibilitySelect и VisibilityPicker несут предупреждение внутри.
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? (name === "node_modules" ? [] : walk(p)) : [p]
  })
}

describe("предупреждение о CC BY-SA", () => {
  it("каждый самодельный выбор видимости показывает PublicTermsNote", () => {
    const bad: string[] = []
    for (const root of ["components", "app"]) {
      for (const full of walk(join(process.cwd(), root))) {
        const rel = full.slice(process.cwd().length + 1)
        if (!/\.tsx$/.test(rel) || /\.test\.tsx$/.test(rel)) continue
        const s = readFileSync(full, "utf8")
        if (s.includes("getVisibilityOptions(") && /visibility:\s*v\b/.test(s) && !s.includes("<PublicTermsNote")) bad.push(rel)
      }
    }
    expect(bad).toEqual([])
  })
})
