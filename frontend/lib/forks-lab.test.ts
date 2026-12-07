import { describe, expect, it } from "vitest"
import { forkCreateError, forkEstimateError, forkRootHref } from "@/lib/forks"

describe("ветвление лаборатории", () => {
  it("ведет к копии лаборатории на ее страницу, а к копии записи на запись", () => {
    expect(forkRootHref("lab", 7)).toBe("/labs/7")
    expect(forkRootHref("hypothesis", 3)).toBe("/hypotheses?id=3&tab=detail")
  })
  it("объясняет лабораторию без цели, а не общей ошибкой", () => {
    expect(forkCreateError(400, { code: "lab_goal" }).key).toBe("forks.errorLabGoal")
    expect(forkEstimateError(400, { code: "lab_goal" }).key).toBe("forks.errorLabGoal")
    expect(forkCreateError(400, "другая причина").key).toBe("forks.error400")
    expect(forkEstimateError(400).key).toBe("forks.errorEstimate400")
  })
})
