import { useEffect, useState } from 'react'
import { Check, Loader2, Minus, X } from 'lucide-react'
import { api, type Trabalho } from '../api'

export function Progresso({ chave, irPara }: { chave: string; irPara: (h: string) => void }) {
  const [t, setT] = useState<Trabalho | null>(null)
  const [erro, setErro] = useState<string | null>(null)

  useEffect(() => {
    let vivo = true
    const tick = async () => {
      try {
        const r = await api.trabalho(chave)
        if (!vivo) return
        setT(r)
        if (r.status === 'ok' && r.resultado_id) { setTimeout(() => irPara(`#/analise/${r.resultado_id}`), 600); return }
        if (r.status === 'erro') return
      } catch (e) { setErro(String((e as Error).message)); return }
      setTimeout(tick, 1200)
    }
    tick()
    return () => { vivo = false }
  }, [chave, irPara])

  return (
    <div className="progresso card">
      <h2 style={{ fontSize: 22 }}>Fazendo o raio-x…</h2>
      <div className="mini">Só leitura: nenhuma tabela, view ou dashboard é alterado e nenhuma linha de dado é lida.</div>
      {t?.status !== 'erro' && <div className="radar"><i /></div>}
      {erro && <div className="aviso erro">{erro}</div>}
      {t?.etapas.map(e => (
        <div key={e.id} className={`etapa ${e.status}`}>
          <div className="ic">{e.status === 'ok' ? <Check size={16} /> : e.status === 'rodando' ? <Loader2 size={16} className="gira" /> :
            e.status === 'erro' ? <X size={16} /> : e.status === 'pulado' ? <Minus size={16} /> : null}</div>
          <div className="txt"><b>{e.rotulo}</b><div>{e.detalhe || (e.status === 'pendente' ? 'aguardando' : '')}{e.segundos != null && e.status === 'ok' ? ` · ${e.segundos}s` : ''}</div></div>
        </div>
      ))}
      {t?.status === 'erro' && (
        <div className="aviso erro" style={{ marginTop: 14 }}>
          <div><b>A análise não terminou.</b><br />{t.erro}<br /><span className="mini">Confira se você tem acesso ao dashboard e ao warehouse, ou use o modo offline com o .lvdash.json.</span></div>
        </div>
      )}
      {t?.status === 'erro' && <button className="btn sec" style={{ marginTop: 14 }} onClick={() => irPara('#/')}>Voltar</button>}
    </div>
  )
}
