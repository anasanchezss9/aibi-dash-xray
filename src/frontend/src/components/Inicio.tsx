import { useEffect, useMemo, useRef, useState } from 'react'
import { FileJson, Gauge, LayoutDashboard, Lock, ScanLine, Search, Sparkles, Table2 } from 'lucide-react'
import { api, fmtData, fmtMs, type DashboardItem, type ResumoAnalise } from '../api'
import { Esqueleto, NotaPill } from './ui'

export function Inicio({ irPara }: { irPara: (h: string) => void }) {
  const [dashs, setDashs] = useState<DashboardItem[] | null>(null)
  const [erroDash, setErroDash] = useState<string | null>(null)
  const [hist, setHist] = useState<ResumoAnalise[] | null>(null)
  const [busca, setBusca] = useState('')
  const [url, setUrl] = useState('')
  const [dias, setDias] = useState(30)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [sobre, setSobre] = useState(false)
  const [perfilar, setPerfilar] = useState(true)
  const inp = useRef<HTMLInputElement>(null)

  const [completo, setCompleto] = useState(true)
  useEffect(() => {
    let vivo = true
    const carregar = () => api.dashboards().then(r => {
      if (!vivo) return
      setDashs(r.itens); setCompleto(r.completo)
      if (!r.completo) setTimeout(carregar, 3000)  // a busca em outras pastas continua em segundo plano
    }).catch(e => { setErroDash(String(e.message || e)); setDashs([]) })
    carregar()
    return () => { vivo = false }
  }, [])
  useEffect(() => {
    api.historico().then(r => setHist(r.itens)).catch(() => setHist([]))
  }, [])

  const filtrados = useMemo(() => (dashs || []).filter(d => !busca || (d.nome || '').toLowerCase().includes(busca.toLowerCase())), [dashs, busca])

  async function analisar(alvo: string) {
    setErro(null); setEnviando(true)
    try { const r = await api.iniciar(alvo, dias); irPara(`#/progresso/${r.trabalho}`) } catch (e) { setErro(String((e as Error).message)) } finally { setEnviando(false) }
  }
  async function enviar(f?: File | null) {
    if (!f) return
    setErro(null); setEnviando(true)
    try { const r = await api.enviarArquivo(f, perfilar); irPara(`#/progresso/${r.trabalho}`) } catch (e) { setErro(String((e as Error).message)) } finally { setEnviando(false) }
  }

  return (
    <>
      <div className="hero">
        <div className="scan" />
        <h1>Raio-X de performance para dashboards AI/BI</h1>
        <p>Descubra por que um dashboard está lento e o que corrigir, no dashboard e nas tabelas que ele usa: diagnóstico com nota de 0 a 100, receitas com exemplo de código e reescrita dos datasets com IA, validada no seu warehouse.</p>
        <div className="chips">
          <span className="chip"><LayoutDashboard size={14} /> lógica: datasets, widgets e filtros</span>
          <span className="chip"><Table2 size={14} /> tabelas: tamanho, arquivos, clustering, tipos</span>
          <span className="chip"><Gauge size={14} /> consultas reais: system.query.history</span>
          <span className="chip"><Sparkles size={14} /> reescrita com IA + EXPLAIN</span>
          <span className="chip"><Lock size={14} /> só leitura, só metadados</span>
        </div>
      </div>

      {erro && <div className="aviso erro" style={{ marginBottom: 14 }}>{erro}</div>}
      <div className="grade-inicio">
        <div className="card">
          <h3><ScanLine size={16} style={{ verticalAlign: -3 }} /> Analisar um dashboard do workspace</h3>
          <div className="sub">Cole a URL ou escolha na lista. A análise roda com a sua identidade: você só vê o que já pode ver.</div>
          <div className="campo">
            <input placeholder="https://…/dashboardsv3/<id>  ou  o ID do dashboard" value={url} onChange={e => setUrl(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && url && analisar(url)} />
            <select className="busca" style={{ flex: '0 0 130px' }} value={dias} onChange={e => setDias(Number(e.target.value))} aria-label="Dias de histórico">
              <option value={7}>7 dias</option><option value={14}>14 dias</option><option value={30}>30 dias</option><option value={60}>60 dias</option>
            </select>
            <button className="btn prim" disabled={!url || enviando} onClick={() => analisar(url)}>Raio-X</button>
          </div>
          <div style={{ position: 'relative', marginTop: 14 }}>
            <Search size={15} style={{ position: 'absolute', left: 11, top: 12, color: 'var(--muted)' }} />
            <input className="busca" style={{ width: '100%', paddingLeft: 32 }} placeholder="Buscar dashboard pelo nome" value={busca} onChange={e => setBusca(e.target.value)} />
          </div>
          {!completo && <div className="mini" style={{ marginTop: 8 }}>Procurando também nas pastas de outras pessoas que você pode ler… {dashs?.length ?? 0} encontrados até agora.</div>}
          <div className="lista">
            {dashs == null && [1, 2, 3, 4].map(i => <div className="item" key={i}><Esqueleto /></div>)}
            {dashs != null && erroDash && <div className="vazio">Não foi possível listar dashboards ({erroDash}). Cole a URL acima.</div>}
            {dashs != null && !erroDash && filtrados.length === 0 && <div className="vazio">Nenhum dashboard encontrado.</div>}
            {filtrados.map(d => (
              <div className="item" key={d.dashboard_id} onClick={() => !enviando && analisar(d.dashboard_id)}>
                <LayoutDashboard size={18} color="var(--slate)" />
                <div className="cresce"><div className="nome">{d.nome}</div><div className="meta">{d.atualizado_em ? `atualizado em ${fmtData(d.atualizado_em)}` : d.dashboard_id}</div></div>
                <button className="btn sec peq" disabled={enviando}>Raio-X</button>
              </div>
            ))}
          </div>
        </div>

        <div style={{ display: 'grid', gap: 18, alignContent: 'start' }}>
          <div className="card">
            <h3><FileJson size={16} style={{ verticalAlign: -3 }} /> Modo offline: enviar o .lvdash.json</h3>
            <div className="sub">Para quem não tem acesso ao ambiente (por exemplo, o SA): a lógica do dashboard já basta para o diagnóstico. Exporte em ⋮ › Exportar.</div>
            <div className={`upload ${sobre ? 'sobre' : ''}`} onClick={() => inp.current?.click()}
              onDragOver={e => { e.preventDefault(); setSobre(true) }} onDragLeave={() => setSobre(false)}
              onDrop={e => { e.preventDefault(); setSobre(false); enviar(e.dataTransfer.files?.[0]) }}>
              <FileJson size={26} /><div style={{ marginTop: 6 }}><b>Arraste o arquivo aqui</b> ou clique para escolher</div>
              <div className="mini">.lvdash.json · nada é publicado, só analisado</div>
            </div>
            <label className="mini linha-flex" style={{ marginTop: 10 }}>
              <input type="checkbox" checked={perfilar} onChange={e => setPerfilar(e.target.checked)} />
              Perfilar as tabelas citadas, se existirem neste workspace
            </label>
            <input ref={inp} type="file" accept=".json" hidden onChange={e => enviar(e.target.files?.[0])} />
          </div>

          <div className="card">
            <h3>Minhas análises</h3>
            <div className="sub">Rode de novo depois das correções para ver o antes e depois.</div>
            {hist == null && <Esqueleto h={60} />}
            {hist != null && hist.length === 0 && <div className="vazio">Nenhuma análise ainda.</div>}
            {hist != null && hist.length > 0 && (
              <div className="lista" style={{ maxHeight: 330, marginTop: 0 }}>
                {hist.map(h => (
                  <div className="item" key={h.id} onClick={() => irPara(`#/analise/${h.id}`)}>
                    <NotaPill n={h.nota} />
                    <div className="cresce"><div className="nome">{h.nome}</div>
                      <div className="meta">{fmtData(h.criado_em)} · {h.modo === 'arquivo' ? 'arquivo' : `p95 ${fmtMs(h.p95_total_ms)}`} · {h.n_achados} achados</div></div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
