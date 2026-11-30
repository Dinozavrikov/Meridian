import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it } from "vitest"
import { STRINGS } from "@/lib/i18n/strings"

// Ключи берутся из самого компонента и сверяются с настоящим словарем.
describe("locale switcher translation keys", () => {
  const source = readFileSync(resolve(process.cwd(), "components/layout/locale-switcher.tsx"), "utf8")
  const used = [...source.matchAll(/["'](localeSwitcher\.[A-Za-z0-9_.]+)["']/g)].map(m => m[1])

  it("every key used by the component exists in the dictionary", () => {
    expect(used).toContain("localeSwitcher.scope.content")
    const dictionary: Record<string, string> = STRINGS
    expect(used.filter(key => !dictionary[key])).toEqual([])
  })
})
