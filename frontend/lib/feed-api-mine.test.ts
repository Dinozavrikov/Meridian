// Настоящий feedApi: параметры перечисляются вручную, новое поле легко потерять.
import { afterEach, expect, it, vi } from "vitest"
import { api, feedApi } from "@/lib/api"

afterEach(() => vi.restoreAllMocks())

it("api mine: sends the filter and asks the lists of the right feed", async () => {
  const get = vi.spyOn(api, "get").mockResolvedValue({ data: {} })
  await feedApi.groupsPublic({ mine: true })
  await feedApi.groupsLab(7, { mine: false })
  await feedApi.assignments(null, "outside", 2)
  await feedApi.assignments(7, "waiting", 1)
  const mine = (n: number) => (get.mock.calls[n][1] as { params: { mine?: boolean } }).params.mine
  expect(mine(0)).toBe(true)
  expect(mine(1)).toBeUndefined()
  expect(get.mock.calls.slice(2)).toEqual([
    ["/api/v1/feed/groups/public/assignments", { params: { bucket: "outside", page: 2, page_size: 20 } }],
    ["/api/v1/feed/groups/lab/7/assignments", { params: { bucket: "waiting", page: 1, page_size: 20 } }],
  ])
})
