"use client"
import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { useStore } from "@/lib/store"
import { authApi } from "@/lib/api"
import { useT } from "@/lib/i18n/useT"
import { useDynamicT } from "@/lib/i18n/useDynamicT"
import { SettingsSection } from "@/components/settings/settings-section"
import { Card } from "@/components/ui/card"
import { Modal } from "@/components/ui/modal"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { AlertTriangle } from "lucide-react"
import { v2 } from "@/lib/theme"

export default function DangerZonePage() {
  const t = useT()
  const { dt } = useDynamicT({ noYo: true })
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const router = useRouter()
  const { setUser } = useStore()
  const [impact, setImpact] = useState<Awaited<ReturnType<typeof authApi.deletionImpact>> | null>(null)
  useEffect(() => {
    if (!open) return
    let alive = true
    // Предупреждение необязательное: если числа не пришли, удалить аккаунт все равно можно.
    ;(async () => {
      try { const d = await authApi.deletionImpact(); if (alive) setImpact(d) } catch { /* без блока */ }
    })()
    return () => { alive = false }
  }, [open])

  const confirmDelete = async () => {
    setLoading(true)
    setError("")
    try {
      await authApi.deleteAccount(password)
      setUser(null)
      router.push("/login")
    } catch (e: any) {
      const detail = e?.response?.data?.detail
      setError(typeof detail === "string" && detail.trim() ? dt(detail) : t("settings.danger.deleteError"))
    } finally {
      setLoading(false)
    }
  }

  return (
    <SettingsSection icon={<AlertTriangle size={16} />} color={v2.red} title={t("settings.danger.title")}>
      <Card>
        <div style={{ fontSize: 13, fontWeight: 700, color: v2.red, marginBottom: 6 }}>{t("settings.danger.deleteAccount")}</div>
        <div style={{ fontSize: 12, color: v2.t3, lineHeight: 1.6, marginBottom: 16 }}>
          {t("settings.danger.deleteWarning")}
        </div>
        <Button variant="danger" onClick={() => setOpen(true)}>{t("settings.danger.deleteForever")}</Button>
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title={t("settings.danger.confirmTitle")} size="sm">
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <p style={{ fontSize: 13, color: v2.t2, margin: 0 }}>
            {t("settings.danger.confirmBody")}
          </p>
          {impact && (
            <div data-testid="delete-impact" style={{ display: "flex", flexDirection: "column", gap: 6, padding: "10px 12px", borderRadius: 10, background: v2.surf2, border: `1px solid ${v2.bd}` }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: v2.t1 }}>{t("settings.danger.impact.title")}</div>
              <div style={{ fontSize: 12, lineHeight: 1.55, color: v2.t2 }}>
                {t("settings.danger.impact.own")}
                {impact.public_records > 0 && <> {t("settings.danger.impact.ownPublic", { records: impact.public_records })}</>}
              </div>
              {impact.branches_by_others > 0 && (
                <div style={{ fontSize: 12, lineHeight: 1.55, color: v2.t2 }}>{t("settings.danger.impact.branches", { n: impact.branches_by_others })}</div>
              )}
              {impact.archived_comments > 0 && (
                <div style={{ fontSize: 12, lineHeight: 1.55, color: v2.t2 }}>{t("settings.danger.impact.comments", { n: impact.archived_comments })}</div>
              )}
            </div>
          )}
          <p style={{ fontSize: 12, color: v2.t3, lineHeight: 1.6, margin: 0 }}>
            {t("settings.danger.snapshotsNote")}
          </p>
          <Input
            type="password" placeholder={t("settings.danger.passwordPlaceholder")} value={password}
            onChange={e => setPassword(e.target.value)}
          />
          {error && <span style={{ fontSize: 12, color: v2.red }}>{error}</span>}
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <Button variant="ghost" onClick={() => setOpen(false)}>{t("actions.cancel")}</Button>
            <Button variant="danger" onClick={confirmDelete} disabled={loading || !password}>
              {loading ? t("settings.danger.deleting") : t("settings.danger.deletePermanently")}
            </Button>
          </div>
        </div>
      </Modal>
    </SettingsSection>
  )
}
