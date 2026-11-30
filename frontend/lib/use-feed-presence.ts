"use client"
import { useEffect, useRef, useState } from "react"
import type { FeedGroup } from "@/lib/feed-groups"
import { EXIT_REMOVE_MS } from "@/lib/feed-motion"

interface UseFeedPresenceArgs {
  groups: FeedGroup[]
  contextKey: string
  reduced: boolean
  list: boolean
}

interface Computed {
  displayGroups: FeedGroup[]
  exiting: Set<string>
}

function compute({
  groups,
  prev,
  prevContext,
  contextKey,
  list,
}: {
  groups: FeedGroup[]; prev: FeedGroup[]; prevContext: string; contextKey: string; list: boolean
}): Computed {
  if (list) {
    // Режим списка без анимации: показываем ответ сервера напрямую.
    return { displayGroups: groups, exiting: new Set() }
  }
  // Смена контекста ленты: сбрасываем présence сразу, без анимации старой коллекции.
  if (prevContext !== contextKey) {
    return { displayGroups: groups, exiting: new Set() }
  }
  const currentKeys = new Set(groups.map(g => g.key))
  // Вышедшие: были в прошлом показе, но пропали из нового ответа.
  // Возвращенные (есть в новом ответе) не считаются вышедшими.
  const exiting = new Set(prev.filter(g => !currentKeys.has(g.key)).map(g => g.key))
  return { displayGroups: buildDisplay(groups, prev, exiting, currentKeys), exiting }
}

/** Порядок показа: оставшиеся и новые — по серверу, уходящие — после ближайшего оставшегося
 *  предшествующего соседа из прежнего показа (или в начале), взаимный порядок уходящих сохраняется. */
function buildDisplay(
  groups: FeedGroup[],
  prev: FeedGroup[],
  exiting: Set<string>,
  currentKeys: Set<string>,
): FeedGroup[] {
  const byPrevKey = new Map(prev.map(g => [g.key, g]))
  const serverIndex = new Map(groups.map((g, i) => [g.key, i]))
  const prevIndex = new Map(prev.map((g, i) => [g.key, i]))

  const entries: { g: FeedGroup; primary: number; secondary: number }[] = []
  for (const g of groups) {
    entries.push({ g, primary: serverIndex.get(g.key)! * 2, secondary: 0 })
  }
  for (const key of exiting) {
    if (currentKeys.has(key)) continue
    const g = byPrevKey.get(key)
    if (!g) continue
    const pi = prevIndex.get(key)
    if (pi == null) continue
    let anchor: number | null = null
    for (let i = pi - 1; i >= 0; i--) {
      if (currentKeys.has(prev[i].key)) {
        anchor = serverIndex.get(prev[i].key)!
        break
      }
    }
    entries.push({
      g,
      primary: anchor == null ? -1 : anchor * 2 + 1,
      secondary: pi,
    })
  }
  entries.sort((a, b) => (a.primary !== b.primary ? a.primary - b.primary : a.secondary - b.secondary))
  return entries.map(e => e.g)
}

function sameCard(a: FeedGroup, b: FeedGroup): boolean {
  return a === b || (a.key === b.key && JSON.stringify(a) === JSON.stringify(b))
}

/** Presence ленты: карточки последнего ответа — свежие уже в том же рендере, уходящие держат место,
 *  у каждой свой таймер, без хранения устаревших копий групп. */
export function useFeedPresence({ groups, contextKey, reduced, list }: UseFeedPresenceArgs) {
  const [prev, setPrev] = useState<FeedGroup[]>([])
  const [prevContext, setPrevContext] = useState<string>("")
  const timersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map())

  // Результат выводится из текущего ответа и памяти прошлого рендера.
  const { displayGroups, exiting } = compute({ groups, prev, prevContext, contextKey, list })

  // Память прошлого показа обновляется прямо в рендере, в том числе когда изменились одни данные:
  // уходящая карточка показывает их последнюю версию. Пока ссылки те же, ничего не сериализуется.
  const same = prevContext === contextKey && prev.length === displayGroups.length
    && prev.every((g, i) => sameCard(g, displayGroups[i]))
  if (!same) {
    setPrev(displayGroups)
    setPrevContext(contextKey)
  }

  // Свой таймер у каждой карточки. Эффект зависит от набора уходящих: прочие рендеры отсчет не трогают.
  const exitingSig = JSON.stringify([...exiting])
  useEffect(() => {
    const timers = timersRef.current
    const keys = new Set<string>(JSON.parse(exitingSig))
    for (const [k, t] of timers) {
      if (keys.has(k)) continue
      clearTimeout(t)
      timers.delete(k)
    }
    for (const k of keys) {
      if (timers.has(k)) continue
      timers.set(k, setTimeout(() => {
        timers.delete(k)
        setPrev(p => p.filter(g => g.key !== k))
      }, reduced ? 0 : EXIT_REMOVE_MS))
    }
  }, [exitingSig, reduced])

  // Таймеры очищаются только при размонтировании.
  useEffect(() => {
    const timers = timersRef.current
    return () => {
      timers.forEach(t => clearTimeout(t))
      timers.clear()
    }
  }, [])

  return { displayGroups, exiting }
}
