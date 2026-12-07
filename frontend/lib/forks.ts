// Чистая логика ветвления (без React): токен, idempotency, оценка с отбрасыванием
// устаревших ответов, доступность кнопки запуска, тексты ошибок, конечные состояния,
// выбор дополнительных записей и сборка extra.

import { ForkCreateIn, ForkEstimate, ForkState, Fork } from "@/lib/api"
import { pluralKey } from "@/lib/i18n/ru-plural"
import { safeEntityHref } from "@/lib/entity-routes"

const CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

/** Токен идемпотентности (8-64 символа). Создается один раз на открытие диалога
 *  и обновляется при любом изменении выбора. */
export function createForkToken(length = 24): string {
  if (length < 8) length = 8
  if (length > 64) length = 64
  const bytes = new Uint8Array(length)
  if (typeof crypto !== "undefined" && crypto.getRandomValues) crypto.getRandomValues(bytes)
  else for (let i = 0; i < length; i++) bytes[i] = Math.floor(Math.random() * CHARSET.length)
  return Array.from(bytes, b => CHARSET[b % CHARSET.length]).join("")
}

export type ForkErrorInfo = { key: string; vars?: Record<string, string | number> }

/** Конечные состояния ветки — опрос прекращается, копия доступна для перехода. */
export const FINAL_FORK_STATES: ForkState[] = ["ready", "failed", "cancelled", "deleted"]

export function isFinalForkState(state: ForkState): boolean {
  return FINAL_FORK_STATES.includes(state)
}

export function isCopyingForkState(state: ForkState): boolean {
  return state === "copying"
}

/** Прогресс копирования: процент, скопировано, всего, пропущено. */
export function forkProgress(fork: Pick<Fork, "total_items" | "done_items" | "skipped_items">) {
  const total = fork.total_items || 0
  const done = fork.done_items ?? 0
  const skipped = fork.skipped_items ?? 0
  const percent = total > 0 ? Math.round(((done + skipped) / total) * 100) : 0
  return { percent: Math.max(0, Math.min(100, percent)), done, total, skipped }
}

/** Что именно превышено в оценке (по записям и/или по байтам файлов). null — помещается. */
export function forkExceeded(estimate: ForkEstimate): { records?: { n: number; max: number }; bytes?: { n: number; max: number } } | null {
  const out: { records?: { n: number; max: number }; bytes?: { n: number; max: number } } = {}
  if (estimate.records > estimate.max_records) out.records = { n: estimate.records, max: estimate.max_records }
  if (estimate.bytes > estimate.max_bytes) out.bytes = { n: estimate.bytes, max: estimate.max_bytes }
  return Object.keys(out).length ? out : null
}

/** Ключи форм числа и исходные числа для сводки оценки. Перевод — через t(). */
export function forkSummary(estimate: ForkEstimate): {
  recordsKey: string; recordsN: number
  filesKey: string; filesN: number
  bytes: number; maxBytes: number; fits: boolean
} {
  return {
    recordsKey: pluralKey("forks.record", estimate.records),
    recordsN: estimate.records,
    filesKey: pluralKey("forks.file", estimate.files),
    filesN: estimate.files,
    bytes: estimate.bytes,
    maxBytes: estimate.max_bytes,
    fits: estimate.fits,
  }
}

/** Человеческий текст ошибки создания ветки по коду HTTP. */
export function forkCreateError(status: number, detail: unknown): ForkErrorInfo {
  switch (status) {
    case 400: return { key: (detail as { code?: string } | null)?.code === "lab_goal" ? "forks.errorLabGoal" : "forks.error400" }
    case 404: return { key: "forks.error404" }
    case 409: return { key: "forks.error409" }
    case 413: return { key: "forks.error413" }
    case 429: return { key: "forks.error429" }
    default: return { key: "forks.errorGeneric" }
  }
}

/** Человеческий текст ошибки оценки по коду HTTP. */
export function forkEstimateError(status: number, detail?: unknown): ForkErrorInfo {
  switch (status) {
    case 400: return { key: (detail as { code?: string } | null)?.code === "lab_goal" ? "forks.errorLabGoal" : "forks.errorEstimate400" }
    case 404: return { key: "forks.error404" }
    case 413: return { key: "forks.error413" }
    default: return { key: "forks.errorGeneric" }
  }
}

/** Доступность кнопки запуска при открытом диалоге. */
export interface ForkLaunchGate {
  disabled: boolean
  reason: "estimating" | "noEstimate" | "notFit" | null
  exceeded: ReturnType<typeof forkExceeded> | null
}

/** Кнопка недоступна, пока идет пересчет оценки, нет успешной оценки, или не помещается в лимит. */
export function forkLaunchGate(estimating: boolean, estimate: ForkEstimate | null): ForkLaunchGate {
  if (estimating) return { disabled: true, reason: "estimating", exceeded: null }
  if (!estimate) return { disabled: true, reason: "noEstimate", exceeded: null }
  if (!estimate.fits) return { disabled: true, reason: "notFit", exceeded: forkExceeded(estimate) }
  return { disabled: false, reason: null, exceeded: null }
}

/** Ключ узла для множества выбранных: "type:id". */
export function forkNodeKey(node: { type: string; id: number }): string {
  return `${node.type}:${node.id}`
}

/** Переключает узел в множестве выбранных, возвращает новое множество. */
export function forkToggle(selected: Set<string>, node: { type: string; id: number }): Set<string> {
  const next = new Set(selected)
  const key = forkNodeKey(node)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  return next
}

/** Собирает extra для запроса estimate/create из множества выбранных узлов. */
export function forkExtra(selected: Set<string>): { type: string; id: number }[] {
  const out: { type: string; id: number }[] = []
  for (const key of selected) {
    const [type, id] = key.split(":")
    if (type && id !== undefined) out.push({ type, id: Number(id) })
  }
  out.sort((a, b) => a.type.localeCompare(b.type) || a.id - b.id)
  return out
}

/** Тело запроса estimate/create: корень + выбранные дополнительные записи. */
export interface ForkEstimateRequest { type: string; id: number; extra: { type: string; id: number }[]; everything?: boolean; scope?: "all" | "chosen" }
export function forkRequestBody(type: string, id: number, selected: Set<string>): ForkEstimateRequest {
  return { type, id, extra: forkExtra(selected) }
}

/** Куда вести к копии: лаборатория живет на своей странице, а не среди записей. */
export function forkRootHref(type: string, id: number | string): string {
  return type === "lab" ? `/labs/${id}` : safeEntityHref(type, id)
}

/** Ключ списка сущности на ее странице, чтобы обновить его после готовности ветки. */
const FORK_LIST_KEYS: Record<string, string[]> = {
  observation: ["observations"], hypothesis: ["hypotheses"], prediction: ["predictions"],
  worldview: ["worldview"], question: ["questions"], task: ["tasks"],
}
export function forkListQueryKey(type: string): string[] | null {
  return FORK_LIST_KEYS[type] ?? null
}

/** Тело запроса создания ветки: корень + выбранные записи + токен идемпотентности. */
export interface ForkCreateRequest { type: string; id: number; token: string; extra: { type: string; id: number }[]; everything?: boolean; scope?: "all" | "chosen"; name?: string }
export function forkCreateBody(type: string, id: number, token: string, selected: Set<string>): ForkCreateRequest {
  return { type, id, token, extra: forkExtra(selected) }
}

/** Запрос оценки с задержкой (debounce).
 *  Каждый вызов request() отменяет предыдущий pending-запрос; его промис разрешится
 *  в "stale", а новый дождется реального ответа. */
export class ForkEstimator {
  private readonly api: (body: ForkEstimateRequest) => Promise<ForkEstimate>
  private readonly delayMs: number
  private seq = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private pending: { id: number; resolve: (v: ForkEstimate | "stale") => void } | null = null

  constructor(api: ForkEstimator["api"], delayMs = 400) {
    this.api = api
    this.delayMs = delayMs
  }

  request(body: ForkEstimateRequest): Promise<ForkEstimate | "stale"> {
    const id = ++this.seq
    if (this.pending) {
      this.pending.resolve("stale")
      this.pending = null
    }
    if (this.timer) {
      clearTimeout(this.timer)
      this.timer = null
    }

    const promise = new Promise<ForkEstimate | "stale">((resolve, reject) => {
      this.pending = { id, resolve }
      this.timer = setTimeout(async () => {
        this.timer = null
        const cur = this.pending
        if (!cur || cur.id !== id) { resolve("stale"); return }
        try {
          const value = await this.api(body)
          if (this.pending?.id !== id) { resolve("stale"); return }
          this.pending = null
          resolve(value)
        } catch (err: any) {
          if (this.pending?.id !== id) { resolve("stale"); return }
          this.pending = null
          // Ошибка актуального запроса — не "stale": доходит до диалога.
          reject(err)
        }
      }, this.delayMs)
    })
    return promise
  }

  /** Отменить pending-запрос оценки (например, при уходе с диалога). */
  cancel(): void {
    if (this.timer) {
      clearTimeout(this.timer)
      this.timer = null
    }
    if (this.pending) {
      this.pending.resolve("stale")
      this.pending = null
    }
  }
}

export type { ForkCreateIn, ForkEstimate, ForkState, Fork }

/** Следит за веткой до конечного состояния. Живет отдельно от окна: его можно закрыть, а списки все равно обновятся. */
export async function watchFork(id: number, get: (id: number) => Promise<Fork>, onState: (f: Fork) => void,
  intervalMs = 2000, maxFailures = 30): Promise<Fork | null> {
  let failures = 0
  for (;;) {
    try {
      const f = await get(id)
      failures = 0
      onState(f)
      if (isFinalForkState(f.state)) return f
    } catch {
      if (++failures >= maxFailures) return null
    }
    await new Promise(r => setTimeout(r, intervalMs))
  }
}

/** Переход с полной перезагрузкой: после удаления ветки открытой записи больше нет. */
export const forkNav = { go: (url: string) => window.location.assign(url) }

/** "cc-by-sa-4.0" -> "CC BY-SA 4.0" */
export const termsLabel = (code: string): string => code.toUpperCase().replace(/^CC-/, "CC ").replace(/-(?=\d)/, " ")
