import { describe, it, expect } from "vitest"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"

// Каждая ссылка, открывающаяся в новой вкладке, обязана брать rel из EXTERNAL_REL (lib/external-link.ts).
// Исключение: ссылка на наш же файл, это не внешний сайт.
const OWN_FILE_LINKS = new Set(["components/labs/lab-files-tab.tsx"])

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const p = join(dir, name)
    return statSync(p).isDirectory() ? (name === "node_modules" ? [] : walk(p)) : [p]
  })
}

describe("внешние ссылки в коде", () => {
  it("каждая ссылка с target=_blank берет rel из EXTERNAL_REL", () => {
    const bad: string[] = []
    for (const root of ["components", "app"]) {
      for (const full of walk(join(process.cwd(), root))) {
        const rel = full.slice(process.cwd().length + 1)
        if (!/\.tsx$/.test(rel) || /\.test\.tsx$/.test(rel) || OWN_FILE_LINKS.has(rel)) continue
        const lines = readFileSync(full, "utf8").split("\n")
        lines.forEach((l, i) => {
          if (l.includes('target="_blank"') && !lines.slice(Math.max(0, i - 1), i + 2).some(x => x.includes("EXTERNAL_REL"))) bad.push(`${rel}:${i + 1}`)
        })
      }
    }
    expect(bad).toEqual([])
  })
})
