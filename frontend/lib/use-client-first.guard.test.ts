import { describe, it, expect } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"

// Директива "use client" обязана идти раньше любого import: иначе Next считает файл серверным
// и сборка падает на первом же хуке. tsc этого не видит, поэтому охраняем отдельно.
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? (name === "node_modules" ? [] : walk(p)) : [p]
  })
}

describe("директива use client", () => {
  it("стоит раньше всех import", () => {
    const bad: string[] = []
    for (const root of ["components", "app", "lib"]) {
      for (const full of walk(join(process.cwd(), root))) {
        const rel = full.slice(process.cwd().length + 1)
        if (!/\.tsx?$/.test(rel) || /\.test\.tsx?$/.test(rel)) continue
        const lines = readFileSync(full, "utf8").split("\n")
        const at = lines.findIndex(l => /^\s*["']use client["'];?\s*$/.test(l))
        if (at > 0 && lines.slice(0, at).some(l => /^import\s/.test(l))) bad.push(rel)
      }
    }
    expect(bad).toEqual([])
  })
})
