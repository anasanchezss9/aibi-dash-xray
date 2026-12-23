import { createContext, useContext } from 'react'

export type Lang = 'en' | 'pt'

// Idioma atual, lido pelas funções de formatação (números e datas) e enviado às rotas da API (?lang=).
export let LANG: Lang = 'en'
export function setLangGlobal(l: Lang) {
  LANG = l
  document.documentElement.lang = l === 'en' ? 'en' : 'pt-BR'
}
export const LOCALE = () => (LANG === 'en' ? 'en-US' : 'pt-BR')

// Valor de um campo bilíngue: o campo *_en quando o idioma é inglês (cai no português se faltar).
export function pickL<T>(l: Lang, pt: T, en?: T | null): T {
  return l === 'en' && en != null ? en : pt
}

export const LangCtx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: 'en', setLang: () => undefined })

export function useI18n() {
  const { lang, setLang } = useContext(LangCtx)
  return { lang, setLang, t: (pt: string, en: string) => (lang === 'en' ? en : pt) }
}

export function idiomaInicial(): Lang {
  const q = new URLSearchParams(location.search).get('lang')
  const salvo = (() => { try { return localStorage.getItem('xray-lang') } catch { return null } })()
  const v = (q || salvo || 'en').toLowerCase()
  const l: Lang = v === 'pt' || v === 'pt-br' ? 'pt' : 'en'
  try { localStorage.setItem('xray-lang', l) } catch { /* sem armazenamento */ }
  return l
}
