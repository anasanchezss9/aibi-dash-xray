import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Loader2, Sparkles, X, XCircle } from 'lucide-react'
import { api, fmtSeg, type Achado, type Analise, type Dataset, type Reescrita } from '../api'
import { Codigo, SevTag } from './ui'

function Validacao({ ok, erro, rotulo }: { ok: boolean | null; erro: string | null; rotulo: string }) {
  if (ok == null) return null
  return ok
    ? <span className="tag-ok"><CheckCircle2 size={14} style={{ verticalAlign: -2 }} /> {rotulo}: compila (EXPLAIN ok)</span>
    : <span className="tag-erro" title={erro || ''}><XCircle size={14} style={{ verticalAlign: -2 }} /> {rotulo}: não compilou</span>
}

export function ResultadoReescrita({ r }: { r: Reescrita }) {
  const p = r.proposta || {}
  const [aba, setAba] = useState<'proposta' | 'original'>('proposta')
  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div className="aviso ia"><Sparkles size={16} style={{ flex: '0 0 16px', marginTop: 2 }} />
        <div><b>Gerado por IA ({r.modelo}) · revise antes de aplicar.</b> O modelo recebeu só metadados (SQL, dimensões, medidas, perfil das tabelas e tempos), nenhuma linha de dado. Nada foi criado nem alterado: a proposta foi apenas validada com EXPLAIN no warehouse.</div>
      </div>
      <div className="card" style={{ padding: 16 }}>
        <div className="linha-flex"><span className="sev baixa" style={{ background: 'var(--navy)' }}>{p.estrategia || 'proposta'}</span>
          <Validacao ok={r.validacao.gold_ok} erro={r.validacao.gold_erro} rotulo="Tabela gold" />
          <Validacao ok={r.validacao.dataset_ok} erro={r.validacao.dataset_erro} rotulo="Novo dataset" />
          <span className="mini">{r.segundos}s · {r.tentativas.length} tentativa(s)</span></div>
        <p style={{ margin: '10px 0 0' }}>{p.resumo}</p>
        {p.ganho_esperado && <p className="mini" style={{ margin: '6px 0 0' }}><b>Ganho esperado:</b> {p.ganho_esperado}</p>}
      </div>
      {(r.validacao.gold_erro || r.validacao.dataset_erro) && (
        <div className="aviso erro"><AlertTriangle size={16} /><div><b>Erro do EXPLAIN</b><br /><span className="mono" style={{ fontSize: 12 }}>{r.validacao.gold_erro || r.validacao.dataset_erro}</span></div></div>
      )}
      {r.ddl_gold && <div><div className="rot">1 · Tabela gold (rodar na carga){p.gold?.atualizacao ? ` · ${p.gold.atualizacao}` : ''}</div><Codigo texto={r.ddl_gold} max={380} /></div>}
      {p.dataset_sql && (
        <div>
          <div className="linha-flex" style={{ marginBottom: 6 }}>
            <div className="rot">{r.ddl_gold ? '2 · ' : ''}SQL do dataset</div>
            <button className={`chipf ${aba === 'proposta' ? 'on' : ''}`} onClick={() => setAba('proposta')}>proposto</button>
            <button className={`chipf ${aba === 'original' ? 'on' : ''}`} onClick={() => setAba('original')}>original</button>
          </div>
          <Codigo texto={aba === 'proposta' ? p.dataset_sql : r.sql_original} max={380} />
        </div>
      )}
      {p.metric_view_yaml && <div><div className="rot">Metric view (YAML)</div><Codigo texto={p.metric_view_yaml} max={320} /></div>}
      {!!p.mudancas?.length && (
        <div className="card" style={{ padding: 16 }}><div className="rot">O que mudou e por quê</div>
          <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{p.mudancas.map((m, i) => <li key={i}><b>{m.o_que}</b> — {m.por_que}</li>)}</ul></div>
      )}
      <div className="lado-a-lado">
        {!!p.riscos?.length && <div className="card" style={{ padding: 16 }}><div className="rot">Riscos</div><ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{p.riscos.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
        {!!p.validar?.length && <div className="card" style={{ padding: 16 }}><div className="rot">Validar antes de aplicar</div><ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{p.validar.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
      </div>
    </div>
  )
}

export function GavetaDataset({ a, ds, onFechar, onReescrito }: { a: Analise; ds: Dataset; onFechar: () => void; onReescrito: (r: Reescrita) => void }) {
  const [rees, setRees] = useState<Reescrita | null>(a.reescritas?.[ds.nome] || null)
  const [rodando, setRodando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const achados: Achado[] = a.achados.filter(x => x.dataset === ds.nome || (x.categoria === 'tabelas' && ds.tabelas.includes(x.alvo)))
  const uso = a.historico?.tempo_por_dataset?.[ds.nome]

  useEffect(() => { const f = (e: KeyboardEvent) => e.key === 'Escape' && onFechar(); window.addEventListener('keydown', f); return () => window.removeEventListener('keydown', f) }, [onFechar])

  async function reescrever() {
    setErro(null); setRodando(true)
    try {
      const { trabalho } = await api.reescrever(a.id, ds.nome)
      for (;;) {
        await new Promise(r => setTimeout(r, 2000))
        const t = await api.trabalho(trabalho)
        if (t.status === 'ok' && t.reescrita) { setRees(t.reescrita); onReescrito(t.reescrita); break }
        if (t.status === 'erro') { setErro(t.erro || 'erro'); break }
      }
    } catch (e) { setErro(String((e as Error).message)) } finally { setRodando(false) }
  }

  return (
    <div className="fundo" onClick={onFechar}>
      <div className="gaveta" onClick={e => e.stopPropagation()}>
        <button className="btn fant fecha" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        <div className="rot">Dataset</div>
        <h2 style={{ fontSize: 22, marginBottom: 8 }}>{ds.nome}</h2>
        <div className="kpis" style={{ gridTemplateColumns: 'repeat(5, 1fr)', margin: '10px 0 16px' }}>
          <div className={`kpi ${ds.consultas_widgets >= 10 ? 'alerta' : ''}`}><div className="v">{ds.consultas_widgets}</div><div className="l">consultas de widgets</div></div>
          <div className={`kpi ${ds.n_ctes >= 5 ? 'alerta' : ''}`}><div className="v">{ds.n_ctes}</div><div className="l">CTEs</div></div>
          <div className="kpi"><div className="v">{ds.n_joins}</div><div className="l">joins ({ds.n_full_outer_join} FULL OUTER)</div></div>
          <div className="kpi"><div className="v">{ds.n_window_sql + ds.n_window_dimensoes}</div><div className="l">window functions</div></div>
          <div className="kpi"><div className="v">{uso ? fmtSeg(uso.tempo_total_s) : '–'}</div><div className="l">tempo real ({uso?.execucoes ?? 0} execuções)</div><div className="f">system.query.history</div></div>
        </div>
        {achados.length > 0 && (
          <div className="card" style={{ padding: 16, marginBottom: 14 }}><div className="rot">Achados deste dataset</div>
            {achados.map((x, i) => <div key={i} className="linha-flex" style={{ marginTop: 8 }}><SevTag s={x.severidade} /><b>{x.regra} · {x.titulo}</b><span className="mini">{x.detalhe}</span></div>)}
          </div>
        )}
        <div className="card" style={{ padding: 16, marginBottom: 14 }}>
          <div className="linha-flex" style={{ justifyContent: 'space-between' }}>
            <div><h3><Sparkles size={16} style={{ verticalAlign: -2, color: 'var(--lava)' }} /> Reescrever com IA</h3>
              <div className="mini">Propõe a tabela gold, o novo SQL do dataset e, quando fizer sentido, a metric view, e valida tudo com EXPLAIN. Leva de 30 a 90 segundos.</div></div>
            <button className="btn prim" disabled={rodando} onClick={reescrever}>{rodando ? <><Loader2 size={15} className="gira" /> Reescrevendo…</> : rees ? 'Gerar de novo' : 'Reescrever'}</button>
          </div>
          {erro && <div className="aviso erro" style={{ marginTop: 10 }}>{erro}</div>}
        </div>
        {rees ? <ResultadoReescrita r={rees} /> : (
          <div><div className="rot">SQL atual do dataset</div><Codigo texto={ds.sql || '(dataset sem SQL)'} max={520} /></div>
        )}
      </div>
    </div>
  )
}
