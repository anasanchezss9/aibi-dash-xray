import { useCallback, useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api, type Quem } from './api'
import { Inicio } from './components/Inicio'
import { Progresso } from './components/Progresso'
import { Analise } from './components/Analise'

function rota() {
  const h = location.hash.replace(/^#\/?/, '')
  const [tipo, id] = h.split('/')
  return { tipo: tipo || 'inicio', id }
}

export function App() {
  const [r, setR] = useState(rota())
  const [quem, setQuem] = useState<Quem | null>(null)
  useEffect(() => { const f = () => { setR(rota()); window.scrollTo(0, 0) }; window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f) }, [])
  useEffect(() => { api.quem().then(setQuem).catch(() => undefined) }, [])
  const irPara = useCallback((h: string) => { location.hash = h }, [])

  return (
    <>
      <header className="topo">
        <div className="logo" onClick={() => irPara('#/')}>
          <img src="/static/favicon.svg" width={30} height={30} alt="" />
          <b>AI/BI Dash <span>X-Ray</span></b>
        </div>
        <div className="espaco" />
        {quem && (
          <div className="usuario">
            <span className="pilula" title={quem.obo ? 'As consultas rodam com o seu token: você só analisa o que já pode ver.' : 'Sem token do usuário: as consultas rodam como o service principal do app.'}>
              <ShieldCheck size={13} /> {quem.obo ? 'como você' : 'como o app'}
            </span>
            {quem.email}
          </div>
        )}
      </header>
      <main className="pagina">
        {r.tipo === 'inicio' && <Inicio irPara={irPara} />}
        {r.tipo === 'progresso' && r.id && <Progresso chave={r.id} irPara={irPara} />}
        {r.tipo === 'analise' && r.id && <Analise key={r.id} id={r.id} irPara={irPara} />}
        <div className="rodape">AI/BI Dash X-Ray · só leitura, só metadados</div>
      </main>
    </>
  )
}
