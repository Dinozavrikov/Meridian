import { cleanup, render } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { FeedStyles } from "@/components/feed/feed-styles"
import { animateEnter, animateExit, EXIT_MS } from "@/lib/feed-motion"

vi.hoisted(() => {
  const g = globalThis as unknown as { process?: unknown }
  g.process ??= { env: {} }
})
afterEach(cleanup)

function mount() {
  const { container } = render(
    <div className="mf" style={{ width: 600 }}>
      <FeedStyles />
      <article className="mf-card">
        <h3>T</h3>
        {[1, 2, 3].map(i => <div key={i} className="mf-member" style={{ height: 44 }}>row {i}</div>)}
        <svg className="mf-graph" width="90" height="90" />
      </article>
      <div data-testid="below">below</div>
    </div>,
  )
  const card = container.querySelector("article") as HTMLElement
  const below = container.querySelector('[data-testid="below"]') as HTMLElement
  return { card, below: () => below.getBoundingClientRect().top }
}
const seek = (card: HTMLElement, time: number) =>
  card.getAnimations({ subtree: true }).forEach(a => { a.pause(); a.currentTime = time })

it("moves the rows apart and then frees the space gradually", () => {
  const { card, below } = mount()
  const start = below()
  const height = card.offsetHeight
  animateExit(card)
  seek(card, 200)
  const [first, second] = [...card.querySelectorAll(".mf-member")].map(r => new DOMMatrix(getComputedStyle(r).transform).m41)
  expect(first).toBeGreaterThan(5)
  expect(second).toBeLessThan(-5)
  const tops: number[] = []
  for (let t = 0; t <= EXIT_MS; t += 35) { seek(card, t); tops.push(below()) }
  const travel = start - tops[tops.length - 1]
  expect(travel).toBeGreaterThan(height * 0.9)
  for (let i = 1; i < tops.length; i++) {
    expect(tops[i]).toBeLessThanOrEqual(tops[i - 1] + 0.5)
  }
})

it("opens room for a new core card gradually", () => {
  const { card } = mount()
  const natural = card.offsetHeight
  animateEnter(card, true)
  seek(card, 0)
  const start = card.offsetHeight
  seek(card, 150)
  const middle = card.offsetHeight
  seek(card, 2000)
  expect(start).toBeLessThan(natural * 0.2)
  expect(middle).toBeGreaterThan(start)
  expect(middle).toBeLessThan(natural)
  expect(Math.abs(card.offsetHeight - natural)).toBeLessThanOrEqual(1)
})

// Скорость соседа под уходящей карточкой. 16 px за 16 мс - порог для обычной карточки.
// Для 900 px порог выше: это осознанный компромисс с потолком длительности.
it.each([[443, 16], [605, 16], [900, 23]])("a %i px card collapses at most %i px per 16 ms", (height, limit) => {
  const { card, below } = mount()
  const filler = document.createElement("div")
  card.append(filler)
  filler.style.height = `${height - card.offsetHeight}px`
  expect(Math.abs(card.offsetHeight - height)).toBeLessThanOrEqual(1)
  const start = below()
  animateExit(card)
  const ends = card.getAnimations({ subtree: true }).map(a => Number(a.effect!.getComputedTiming().endTime))
  expect(Math.max(...ends)).toBeLessThanOrEqual(EXIT_MS)
  const at = (t: number) => { seek(card, t); return below() }
  let peak = 0
  for (let t = 0; t <= EXIT_MS; t += 2) peak = Math.max(peak, at(t) - at(t + 16))
  expect(start - at(EXIT_MS)).toBeGreaterThanOrEqual(height)
  expect(peak).toBeLessThanOrEqual(limit)
})
