"use client"
import { createContext, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react"
import { hideCard, revealCard, slideFrom } from "@/lib/feed-motion"

/** Сообщить о назначении: size найденной в ленте карточки или null, если показать ее нельзя. */
export type Announce = (size: number | null) => void

export interface CoreRevealApi {
  begin: (key: string) => void
  done: (key: string, announce?: Announce) => void
  cancel: (key: string) => void
}
/** Вне ленты провайдера нет: на странице записи показывать нечего. */
export const CoreRevealContext = createContext<CoreRevealApi | null>(null)
export type RevealNotice = "filtered" | "missing" | "failed"

interface Request { id: number; key: string; ready: boolean; had: boolean }

const findCard = (root: HTMLElement | null, key: string) =>
  root?.querySelector<HTMLElement>(`[data-group-key="${key}"]`) ?? null

export function useCoreReveal(o: {
  rootRef: RefObject<HTMLElement | null>; keys: string[]; loading: boolean; list: boolean; filtered: boolean; reduced: boolean
  hasNextPage: boolean; fetchingNextPage: boolean; pageError: boolean; fetchNextPage: () => unknown
  sizeOf?: (key: string) => number | undefined
}) {
  const { rootRef, keys, loading, list, filtered, reduced, hasNextPage, fetchingNextPage, pageError, fetchNextPage } = o
  const [request, setRequest] = useState<Request | null>(null)
  const seq = useRef(0)
  const known = useRef<Set<string>>(new Set())
  const handled = useRef(0)
  const hold = useRef<Animation | null>(null)
  const signature = keys.join("|")
  useEffect(() => { known.current = new Set(signature.split("|")) }, [signature])

  const release = () => { hold.current?.cancel(); hold.current = null }

  // Каждое назначение получает ровно одно сообщение. Ждет только последнее: остальные сообщаются сразу.
  const pending = useRef<{ key: string; announce: Announce } | null>(null)
  const current = useRef<string | null>(null)
  const cancelled = useRef<Set<string>>(new Set())
  const mounted = useRef(true)
  const flush = useCallback((size: number | null) => {
    const waitingFor = pending.current
    pending.current = null
    waitingFor?.announce(size)
  }, [])
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; flush(null) }
  }, [flush])
  const sizes = useRef(o.sizeOf)
  useLayoutEffect(() => { sizes.current = o.sizeOf })

  const begin = useCallback((key: string) => {
    flush(null)
    cancelled.current.delete(key)
    current.current = key
    seq.current += 1
    setRequest({ id: seq.current, key, ready: false, had: known.current.has(key) })
  }, [flush])
  const done = useCallback((key: string, announce?: Announce) => {
    if (cancelled.current.has(key)) return
    if (announce) {
      if (!mounted.current || current.current !== key) announce(null)
      else pending.current = { key, announce }
    }
    setRequest(r => (r && r.key === key ? { ...r, ready: true } : r))
  }, [])
  const cancel = useCallback((key: string) => {
    cancelled.current.add(key)
    if (pending.current?.key === key) pending.current = null
    setRequest(r => (r && r.key === key ? null : r))
  }, [])
  const api = useMemo<CoreRevealApi>(() => ({ begin, done, cancel }), [begin, done, cancel])

  // Новую карточку прячем в том же кадре, в котором она появилась.
  useLayoutEffect(() => {
    if (!request) { release(); return }
    if (request.had || reduced || list || hold.current) return
    const el = findCard(rootRef.current, request.key)
    if (el) hold.current = hideCard(el)
  })

  const present = !!request && keys.includes(request.key)
  const waiting = !!request?.ready && !list && !loading && !present
  const notice: RevealNotice | null = !waiting ? null
    : pageError ? "failed" : hasNextPage || fetchingNextPage ? null : filtered ? "filtered" : "missing"
  useEffect(() => { if (notice) flush(null) }, [notice, flush])

  useEffect(() => {
    if (!request?.ready || loading || handled.current === request.id) return
    const id = request.id
    const finish = () => setRequest(r => (r && r.id === id ? null : r))
    if (list) { handled.current = id; flush(null); void Promise.resolve().then(finish); return }
    if (!present) {
      if (hasNextPage && !fetchingNextPage && !pageError) fetchNextPage()
      return
    }
    const el = findCard(rootRef.current, request.key)
    if (!el) return
    handled.current = id
    flush(sizes.current?.(request.key) ?? null)
    const held = hold.current
    hold.current = null
    void revealCard(el, { had: request.had, reduced, hold: held }).then(finish)
  }, [request, signature, present, loading, list, reduced, hasNextPage, fetchingNextPage, pageError, fetchNextPage, rootRef, flush])

  // Положения запоминаются после каждого рендера; переезд нужен, только когда сменился взаимный порядок.
  const places = useRef<{ key: string; top: number }[]>([])
  useLayoutEffect(() => {
    const cards = [...(rootRef.current?.querySelectorAll<HTMLElement>("[data-group-key]") ?? [])]
    const now = cards.map(el => ({ el, key: el.dataset.groupKey as string, top: el.offsetTop }))
    const before = new Map(places.current.map(p => [p.key, p.top]))
    const common = new Set(now.filter(p => before.has(p.key)).map(p => p.key))
    const order = (list: { key: string }[]) => list.filter(p => common.has(p.key)).map(p => p.key).join("|")
    if (!reduced && order(places.current) !== order(now)) {
      for (const p of now) {
        const old = before.get(p.key)
        if (old !== undefined && old !== p.top && p.key !== request?.key) slideFrom(p.el, old - p.top)
      }
    }
    places.current = now.map(({ key, top }) => ({ key, top }))
  })

  return { api, notice, dismiss: () => setRequest(null) }
}
