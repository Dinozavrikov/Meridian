import { describe, it, expect } from "vitest"
import { sanitizeHtml } from "@/lib/sanitize-html"
import { EXTERNAL_REL } from "@/lib/external-link"

function anchors(html: string) {
  const box = document.createElement("div")
  box.innerHTML = sanitizeHtml(html)
  return [...box.querySelectorAll("a")].map(a => a.getAttribute("rel"))
}

describe("внешние ссылки в пользовательском HTML", () => {
  it("внешним ссылкам ставится nofollow, внутренним нет", () => {
    const rels = anchors('<a href="https://x.example/p">1</a><a href="//cdn.example/y">2</a><a href="meridian://hypothesis/1">3</a><a href="/hypotheses">4</a>')
    expect(rels).toEqual([EXTERNAL_REL, EXTERNAL_REL, null, null])
    expect(EXTERNAL_REL).toContain("nofollow")
  })
  it("чужой rel не перебивает наш", () => {
    expect(anchors('<a href="https://x.example" rel="follow">1</a>')).toEqual([EXTERNAL_REL])
  })
  it("target=_blank на внутренней ссылке остается с noopener", () => {
    expect(anchors('<a href="/p" target="_blank">1</a>')).toEqual(["noopener noreferrer"])
  })
})
