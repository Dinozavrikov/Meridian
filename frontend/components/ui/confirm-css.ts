import { v2 } from "@/lib/theme"

// Стили окна подтверждения; их же берут окна ветвления и публикации.
export const CONFIRM_CSS = `
@keyframes cf-fade{from{opacity:0}to{opacity:1}}
@keyframes cf-pop{from{opacity:0;transform:translateY(10px) scale(.97)}to{opacity:1;transform:none}}
.cf-overlay{position:fixed;inset:0;z-index:400;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(5,6,10,.72);backdrop-filter:blur(4px);animation:cf-fade .16s ease}
.cf-card{width:100%;max-width:400px;box-sizing:border-box;padding:22px;border-radius:16px;background:${v2.surf};border:1px solid ${v2.bd2};box-shadow:0 24px 60px rgba(0,0,0,.55);animation:cf-pop .2s cubic-bezier(.2,.9,.3,1)}
.cf-btns{display:flex;justify-content:flex-end;gap:10px;margin-top:22px}
.cf-btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:38px;padding:0 16px;border-radius:10px;font:600 13.5px/1 ${v2.fontSans};cursor:pointer;transition:filter .12s,background .12s,border-color .12s}
.cf-btn:focus-visible{outline:2px solid var(--cf);outline-offset:2px}
.cf-cancel{background:transparent;border:1px solid ${v2.bd2};color:${v2.t2}}
.cf-cancel:hover{background:${v2.surf2};color:${v2.t1}}
.cf-ok{border:1px solid transparent;background:var(--cf);color:#0b0d14}
.cf-ok:hover{filter:brightness(1.1)}
.cf-kbd{font:500 11px ${v2.fontMono};color:${v2.t4};border:1px solid ${v2.bd2};border-radius:5px;padding:2px 5px}
@media (max-width:480px){.cf-btns{flex-direction:column-reverse}.cf-btn{width:100%;min-height:44px}.cf-kbd{display:none}}
@media (prefers-reduced-motion:reduce){.cf-overlay,.cf-card{animation:none}}
`
