import { useCallback, useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api, type Quem } from './api'
import { Inicio } from './components/Inicio'
import { Progresso } from './components/Progresso'
import { Analise } from './components/Analise'
import { LangCtx, idiomaInicial, setLangGlobal, useI18n, type Lang } from './i18n'

function rota() {
  const h = location.hash.replace(/^#\/?/, '')
  const [tipo, id] = h.split('/')
  return { tipo: tipo || 'inicio', id }
}

function Topo({ quem, irPara }: { quem: Quem | null; irPara: (h: string) => void }) {
  const { lang, setLang, t } = useI18n()
  const trocar = (l: Lang) => {
    setLang(l)
    try { localStorage.setItem('xray-lang', l) } catch { /* sem armazenamento */ }
    const url = new URL(location.href); url.searchParams.set('lang', l); history.replaceState(null, '', url.toString())
  }
  return (
    <header className="topo">
      <div className="logo" onClick={() => irPara('#/')}>
        <img src="/static/favicon.svg" width={30} height={30} alt="" />
        <b>AI/BI Dash <span>X-Ray</span></b>
      </div>
      <div className="espaco" />
      <div className="idioma" role="group" aria-label={t('Idioma', 'Language')}>
        {(['en', 'pt'] as Lang[]).map(l => (
          <button key={l} className={`chipf ${lang === l ? 'on' : ''}`} aria-pressed={lang === l} onClick={() => trocar(l)}>{l === 'en' ? 'EN' : 'PT'}</button>
        ))}
      </div>
      {quem && (
        <div className="usuario">
          <span className="pilula" title={quem.obo
            ? t('As consultas rodam com o seu token: você só analisa o que já pode ver.', 'Queries run with your token: you only analyze what you can already see.')
            : t('Sem token do usuário: as consultas rodam como o service principal do app.', 'No user token: queries run as the app service principal.')}>
            <ShieldCheck size={13} /> {quem.obo ? t('como você', 'as you') : t('como o app', 'as the app')}
          </span>
          {quem.email}
        </div>
      )}
    </header>
  )
}

export function App() {
  const [lang, setLangState] = useState<Lang>(() => idiomaInicial())
  setLangGlobal(lang)  // antes de renderizar os filhos: formatação e rótulos já saem no idioma escolhido
  const setLang = useCallback((l: Lang) => { setLangGlobal(l); setLangState(l) }, [])
  const [r, setR] = useState(rota())
  const [quem, setQuem] = useState<Quem | null>(null)
  useEffect(() => { const f = () => { setR(rota()); window.scrollTo(0, 0) }; window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f) }, [])
  useEffect(() => { api.quem().then(setQuem).catch(() => undefined) }, [])
  const irPara = useCallback((h: string) => { location.hash = h }, [])

  return (
    <LangCtx.Provider value={{ lang, setLang }}>
      <Topo quem={quem} irPara={irPara} />
      <main className="pagina">
        {r.tipo === 'inicio' && <Inicio irPara={irPara} />}
        {r.tipo === 'progresso' && r.id && <Progresso chave={r.id} irPara={irPara} />}
        {r.tipo === 'analise' && r.id && <Analise key={`${r.id}-${lang}`} id={r.id} irPara={irPara} />}
        <Rodape />
      </main>
    </LangCtx.Provider>
  )
}

function Rodape() {
  const { t } = useI18n()
  return <div className="rodape">{t('AI/BI Dash X-Ray · só leitura, só metadados · Field Toolbox', 'AI/BI Dash X-Ray · read-only, metadata only · Field Toolbox')}</div>
}
