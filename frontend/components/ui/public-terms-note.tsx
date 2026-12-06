"use client"
import { useT } from "@/lib/i18n/useT"
import { ink } from "@/lib/theme"

/** Предупреждение под выбором видимости: публичное значит CC BY-SA 4.0 и назад не отзывается. */
export function PublicTermsNote({ visible }: { visible: boolean }) {
  const t = useT()
  if (!visible) return null
  return <p role="note" style={{ margin: "8px 0 0", fontSize: 12, lineHeight: 1.5, color: ink.muted }}>{t("visibility.publicTerms")}</p>
}
