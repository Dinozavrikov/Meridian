// Движение карточек ленты. Длительности только здесь: таймер удаления и кадры не должны расходиться.
const PART_MS = 320
const STAGGER_MS = 50
const MAX_STAGGER = 5
const COLLAPSE_DELAY_MS = 260
// Схлопывание тем дольше, чем выше карточка, чтобы соседи не прыгали.
// Потолок не дает высокой карточке уходить слишком долго: выше примерно 600 px скорость растет.
const COLLAPSE_MIN_MS = 480
const COLLAPSE_MAX_MS = 1100
const COLLAPSE_MS_PER_PX = 1.8
const collapseMs = (height: number) =>
  Math.min(COLLAPSE_MAX_MS, Math.max(COLLAPSE_MIN_MS, Math.round(height * COLLAPSE_MS_PER_PX)))
/** Самое долгое исчезновение: по нему удаляется карточка любой высоты. */
export const EXIT_MS = COLLAPSE_DELAY_MS + COLLAPSE_MAX_MS
/** Запас, чтобы удаление из дерева не обрезало последние кадры. */
export const EXIT_REMOVE_MS = EXIT_MS + 80
const EASE = "cubic-bezier(.4,0,.2,1)"
/** Ближе к равномерной: при той же длительности ниже пиковая скорость. */
const COLLAPSE_EASE = "cubic-bezier(.4,0,.6,1)"
const POP = "cubic-bezier(.3,1.6,.5,1)"

export const prefersReducedMotion = () =>
  typeof window !== "undefined" && typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches

const canAnimate = (el: Element) => typeof (el as HTMLElement).animate === "function"
const rows = (card: HTMLElement) => [...card.querySelectorAll<HTMLElement>(".mf-member")]
const delayOf = (i: number, step: number) => Math.min(i, MAX_STAGGER) * step

/** Измеренная коробка карточки и она же, свернутая в ноль. */
function boxes(card: HTMLElement) {
  const cs = getComputedStyle(card)
  const frame = { boxSizing: "border-box", overflow: "hidden" }
  const full = {
    ...frame, height: `${card.offsetHeight}px`, marginBottom: cs.marginBottom,
    paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom,
    borderTopWidth: cs.borderTopWidth, borderBottomWidth: cs.borderBottomWidth,
  }
  const flat = { ...frame, height: "0px", marginBottom: "0px", paddingTop: "0px", paddingBottom: "0px", borderTopWidth: "0px", borderBottomWidth: "0px" }
  return { full, flat }
}

/** Исчезновение: связи расходятся, затем карточка освобождает место. Возвращает кадры для отмены. */
export function animateExit(card: HTMLElement): Animation[] {
  if (!canAnimate(card)) return []
  const { full, flat } = boxes(card)
  const out: Animation[] = rows(card).map((row, i) => row.animate(
    [{ opacity: 1, transform: "none" }, { opacity: 0, transform: `translateX(${i % 2 ? -64 : 64}px)` }],
    { duration: PART_MS, delay: delayOf(i, STAGGER_MS), easing: EASE, fill: "forwards" }))
  const graph = card.querySelector(".mf-graph")
  if (graph) out.push(graph.animate(
    [{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(1.6)" }],
    { duration: PART_MS + 100, delay: 100, easing: EASE, fill: "forwards" }))
  out.push(card.animate(
    [{ ...full, opacity: 1 }, { ...flat, opacity: 0 }],
    { duration: collapseMs(card.offsetHeight), delay: COLLAPSE_DELAY_MS, easing: COLLAPSE_EASE, fill: "both" }))
  return out
}

/** Появление по назначению. grow: карточки не было, место под нее раздвигается постепенно. */
export function animateEnter(card: HTMLElement, grow: boolean): void {
  if (!canAnimate(card)) return
  if (grow) {
    const { full, flat } = boxes(card)
    card.animate([flat, full], { duration: 380, easing: EASE })
  }
  card.animate([{ opacity: 0, transform: "translateY(18px) scale(.97)" }, { opacity: 1, transform: "none" }], { duration: 450, easing: EASE })
  const accent = getComputedStyle(card).getPropertyValue("--mf-accent").trim() || "currentColor"
  card.animate(
    [{ boxShadow: `0 0 0 0 ${accent}` }, { boxShadow: `0 0 0 2px ${accent}`, offset: 0.35 }, { boxShadow: "0 0 0 10px transparent" }],
    { duration: 1100, delay: 300 })
  rows(card).forEach((row, i) => row.animate(
    [{ opacity: 0, transform: "translateX(-14px)" }, { opacity: 1, transform: "none" }],
    { duration: 350, delay: 300 + delayOf(i, 110), easing: EASE, fill: "backwards" }))
  card.querySelector(".mf-graph")?.animate([{ transform: "scale(.3)" }, { transform: "scale(1)" }], { duration: 500, easing: POP })
}

/** Прячет карточку, пока до нее едет прокрутка, чтобы она не мигала перед анимацией. */
export function hideCard(card: HTMLElement): Animation | null {
  return canAnimate(card) ? card.animate([{ opacity: 0 }, { opacity: 0 }], { duration: 1, fill: "forwards" }) : null
}

function onScreen(el: HTMLElement) {
  const r = el.getBoundingClientRect()
  return r.top >= 0 && (r.bottom <= window.innerHeight || r.top < window.innerHeight / 2)
}

function settled(el: HTMLElement, limit = 1500): Promise<void> {
  return new Promise(done => {
    const start = performance.now()
    let last = el.getBoundingClientRect().top, still = 0
    const step = () => {
      const top = el.getBoundingClientRect().top
      still = Math.abs(top - last) < 0.5 ? still + 1 : 0
      last = top
      if (still >= 6 || performance.now() - start > limit) done()
      else requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  })
}

/** Показать карточку назначенного ядра: прокрутить, только если ее не видно, затем анимировать. */
export async function revealCard(el: HTMLElement, o: { had: boolean; reduced: boolean; hold: Animation | null }): Promise<void> {
  const away = !onScreen(el)
  let hold = o.hold
  if (away) {
    if (!o.reduced) hold ??= hideCard(el)
    el.scrollIntoView?.({ behavior: o.reduced ? "auto" : "smooth", block: el.offsetHeight > window.innerHeight ? "start" : "center" })
    if (!o.reduced) await settled(el)
  }
  hold?.cancel()
  if (!o.reduced) animateEnter(el, !o.had && !away)
}

/** Перестановка сохранившихся карточек: они переезжают, а не перескакивают. */
export function slideFrom(card: HTMLElement, delta: number): void {
  if (canAnimate(card)) card.animate([{ transform: `translateY(${delta}px)` }, { transform: "none" }], { duration: 420, easing: EASE })
}
