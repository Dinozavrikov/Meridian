// Главная страница: списки и ключи текстов. Тексты лежат в lib/i18n/strings.ts (sitePage.home.*), числа и списки
// берутся из единых источников в коде (типы записей, стадии, уровни видимости, влияния на убеждения, модель зрелости).
import { VISIBILITY_LEVELS } from "@/lib/visibility-levels"
import { SANDBOX_DATA_KEYS } from "@/lib/site/sandbox"

export const HOME_KEYS = {
  eyebrow: "footer.tagline",
  title: "sitePage.home.title",
  lead: "sitePage.home.lead",
  ctaRegister: "sitePage.home.cta.register",
  ctaLogin: "sitePage.home.cta.login",
  ctaApp: "sitePage.home.cta.app",
  ctaSandbox: "sitePage.home.cta.sandbox",
  ctaQuiz: "sitePage.home.cta.quiz",
  privacy: "sitePage.home.privacy",
} as const

export const PASSPORT_KEYS = {
  label: "sitePage.home.passport.label",
  example: "sitePage.home.passport.example",
  idea: "sitePage.home.passport.idea",
  maturity: "sitePage.home.passport.maturity",
  level: "sitePage.home.passport.level",
  support: "sitePage.home.passport.support",
  supportText: "sitePage.home.passport.supportText",
  blind: "sitePage.home.passport.blind",
  blindText: "sitePage.home.passport.blindText",
  forecast: "sitePage.home.passport.forecast",
  forecastText: "sitePage.home.passport.forecastText",
  confidence: "sitePage.home.passport.confidence",
  note: "sitePage.home.passport.note",
} as const

/** Значения придуманного примера на карточке (на ней стоит пометка «пример»). Уровень не выше верхней границы модели зрелости. */
export const EXAMPLE = { level: 2, confidence: 70 } as const

export const SECTION_KEYS = {
  quiz: { title: "sitePage.home.quiz.title", lead: "sitePage.home.quiz.lead" },
  sandbox: { title: "sitePage.home.sandbox.title", lead: "sitePage.home.sandbox.lead" },
  steps: { title: "sitePage.home.steps.title", lead: "sitePage.home.steps.lead" },
  fork: { title: "sitePage.home.fork.title", lead: "sitePage.home.fork.lead" },
  computes: { title: "sitePage.home.computes.title", lead: "sitePage.home.computes.lead" },
  records: { title: "sitePage.home.records.title", lead: "sitePage.home.records.lead" },
  audience: { title: "sitePage.home.audience.title", lead: "sitePage.home.audience.lead" },
  data: { title: "sitePage.home.data.title", lead: "sitePage.home.data.lead" },
  final: { title: "sitePage.home.final.title", lead: "sitePage.home.final.lead" },
} as const

export const STEP_IDS = ["observe", "hypothesize", "predict", "close"] as const
export type StepId = (typeof STEP_IDS)[number]
/** Тип записи, чьим цветом помечен шаг (цвета лежат в TYPE_COLORS). */
export const STEP_TYPE: Record<StepId, string> = {
  observe: "observation", hypothesize: "hypothesis", predict: "prediction", close: "prediction",
}
export const stepKeys = (id: StepId) => ({ title: `sitePage.home.step.${id}.title`, text: `sitePage.home.step.${id}.text` })

/** Два придуманных примера ветвления: чужая проверка как отправная точка и своя проверка с нуля. */
export const FORK_EXAMPLE_IDS = ["personal", "work"] as const
export type ForkExampleId = (typeof FORK_EXAMPLE_IDS)[number]
export const FORK_KEYS = {
  aria: "sitePage.home.fork.aria",
  badge: "sitePage.home.fork.badge",
  authorLabel: "sitePage.home.fork.authorLabel",
  youLabel: "sitePage.home.fork.youLabel",
  copyStep: "sitePage.home.fork.copyStep",
  footer: "sitePage.home.fork.footer",
  emptyHint: "sitePage.home.fork.emptyHint",
  btnFork: "sitePage.home.fork.btnFork",
  btnOwn: "sitePage.home.fork.btnOwn",
  btnUpdate: "sitePage.home.fork.btnUpdate",
  btnAgain: "sitePage.home.fork.btnAgain",
  updateTitle: "sitePage.home.fork.updateTitle",
  updateMine: "sitePage.home.fork.updateMine",
  updateTheirs: "sitePage.home.fork.updateTheirs",
  updateHint: "sitePage.home.fork.updateHint",
} as const
/** Кнопка под примером ветвления на каждом шаге: ветвить, сделать свой прогноз, получить обновление, начать сначала. */
export const FORK_BUTTON_KEYS = [FORK_KEYS.btnFork, FORK_KEYS.btnOwn, FORK_KEYS.btnUpdate, FORK_KEYS.btnAgain] as const
const FORK_EXAMPLE_FIELDS = ["tab", "idea", "forecast", "result", "yourIdea", "yourForecast", "gain", "update"] as const
export type ForkExampleField = (typeof FORK_EXAMPLE_FIELDS)[number]
export const forkExampleKeys = (id: ForkExampleId) =>
  Object.fromEntries(FORK_EXAMPLE_FIELDS.map(f => [f, `sitePage.home.fork.${id}.${f}`])) as Record<ForkExampleField, string>

export const COMPUTE_IDS = ["maturity", "independence", "blind", "calibration", "contradictions", "patterns"] as const
export type ComputeId = (typeof COMPUTE_IDS)[number]
export const computeKeys = (id: ComputeId) => ({ title: `sitePage.home.compute.${id}.title`, text: `sitePage.home.compute.${id}.text` })
/** Заголовок карточки зрелости, пока границы шкалы едут с сервера: без чисел. */
export const MATURITY_PENDING_KEY = "sitePage.home.compute.maturity.titlePending"

/** Основы ключей с формами числа (One, Few, Many): форму выбирает pluralKey по правилам русского языка. */
export const COUNT_BASES = {
  records: "sitePage.home.records.count",
  stages: "sitePage.home.stages.count",
  visibility: "sitePage.home.vis.count",
} as const
export const visKey = (value: string) => `sitePage.home.vis.${value}`

export const RECORDS_KEYS = {
  influence: "sitePage.home.records.influence",
  stagesText: "sitePage.home.stages.text",
  visText: "sitePage.home.vis.text",
  labNote: "sitePage.home.records.labNote",
} as const

export const AUDIENCE_KEYS = {
  decideTitle: "sitePage.home.audience.decide.title",
  decideText: "sitePage.home.audience.decide.text",
  decideExtra: "sitePage.home.audience.decide.extra",
  researchTitle: "sitePage.home.audience.research.title",
  researchText: "sitePage.home.audience.research.text",
  researchExample: "sitePage.home.audience.research.example",
  note: "sitePage.home.audience.note",
} as const

export const DATA_ITEM_IDS = ["records", "consent", "trackers", "passwords", "history"] as const
export const dataItemKey = (id: (typeof DATA_ITEM_IDS)[number]) => `sitePage.home.data.item.${id}`
export const DATA_LINK_KEY = "sitePage.home.data.link"

export const FINAL_KEYS = { docs: "sitePage.home.final.docs" } as const

/** Примеры под текстами есть не у каждого пункта: null значит, что строки нет. */
const COMPUTE_WITH_EXAMPLE: readonly ComputeId[] = ["maturity", "independence", "calibration"]
export const computeExampleKey = (id: ComputeId) => (COMPUTE_WITH_EXAMPLE.includes(id) ? `sitePage.home.compute.${id}.example` : null)
export const stepExampleKey = (id: StepId) => (id === "close" ? `sitePage.home.step.${id}.example` : null)

const FORMS = ["One", "Few", "Many"] as const

/** Все ключи, которые обязаны существовать для данных этого файла. */
export const DATA_KEYS: string[] = [
  ...Object.values(HOME_KEYS),
  ...Object.values(PASSPORT_KEYS),
  ...Object.values(RECORDS_KEYS),
  ...Object.values(AUDIENCE_KEYS),
  ...Object.values(FINAL_KEYS),
  ...Object.values(FORK_KEYS),
  ...FORK_EXAMPLE_IDS.flatMap(id => Object.values(forkExampleKeys(id))),
  ...SANDBOX_DATA_KEYS,
  ...Object.values(SECTION_KEYS).flatMap(k => [k.title, k.lead]),
  ...STEP_IDS.flatMap(id => Object.values(stepKeys(id))),
  ...COMPUTE_IDS.flatMap(id => Object.values(computeKeys(id))),
  MATURITY_PENDING_KEY,
  DATA_LINK_KEY,
  ...DATA_ITEM_IDS.map(dataItemKey),
  ...[...COMPUTE_IDS.map(computeExampleKey), ...STEP_IDS.map(stepExampleKey)]
    .filter((k): k is string => k !== null),
  ...Object.values(COUNT_BASES).flatMap(base => FORMS.map(f => `${base}${f}`)),
  ...VISIBILITY_LEVELS.map(l => visKey(l.value)),
]
