"use client"
// Меню добавления там, где есть лаборатория: карточка ее ленты, страница ее записи, боковая колонка гипотез.
// Участнику лаборатория передается: без нее запись получалась личной и в лаборатории не появлялась.
// Постороннему не передается: сервер отклонил бы создание записи.
import type { ComponentProps } from "react"
import { EntityQuickAddMenu } from "@/components/entities/entity-quick-add-menu"
import { useMyLabs } from "@/lib/use-my-labs"

type MenuProps = Omit<ComponentProps<typeof EntityQuickAddMenu>, "labId">

function MemberAwareMenu({ parentLabId, ...menu }: MenuProps & { parentLabId: number }) {
  const { data: labs, isLoading } = useMyLabs()
  // Пока участие неизвестно, меню не показывается: быстрый клик создал бы личную запись.
  if (isLoading) return null
  const member = (labs as { id: number }[]).some(l => l.id === parentLabId)
  return <EntityQuickAddMenu {...menu} labId={member ? parentLabId : null} />
}

export function LabAwareAddMenu({ parentLabId, signedIn, ...menu }: MenuProps & { parentLabId: number | null; signedIn: boolean }) {
  if (!signedIn || parentLabId == null) return <EntityQuickAddMenu {...menu} />
  return <MemberAwareMenu parentLabId={parentLabId} {...menu} />
}
