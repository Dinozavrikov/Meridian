// Внешние ссылки не передают вес и не дают странице доступ к window.opener.
// ugc: ссылку написал пользователь, а не мы; для наших собственных ссылок он безвреден.
export const EXTERNAL_REL = "nofollow ugc noopener noreferrer"
/** Адрес ведет за пределы сайта: полный http(s) или без схемы (//host). */
export const EXTERNAL_HREF = /^(?:https?:)?\/\//i
