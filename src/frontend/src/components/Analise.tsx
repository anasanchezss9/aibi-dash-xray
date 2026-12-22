import { Fragment, useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowDownRight, ArrowUpRight, ExternalLink, FileDown, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react'
import { api, fmtData, fmtDec, fmtMs, fmtNum, fmtPct, fmtSeg, type Achado, type Analise as TAnalise, type Dataset, type Receita, type Reescrita, type Sev } from '../api'
import { Anel, Calor, Codigo, corNota, Esqueleto, SevTag } from './ui'
import { GavetaDataset, ResultadoReescrita } from './Reescrita'

type Aba = 'raiox' | 'achados' | 'tabelas' | 'consultas' | 'ia'

export function Analise({ id, irPara }: { id: string; irPara: (h: string) => void }) {
  const [a, setA] = useState<TAnalise | null>(null)
  const [rec, setRec] = useState<Record<string, Receita>>({})
  const [erro, setErro] = useState<string | null>(null)
  const [aba, setAba] = useState<Aba>('raiox')
  const [ds, setDs] = useState<Dataset | null>(null)
  const [refazendo, setRefazendo] = useState(false)

  useEffect(() => {
    api.analise(id).then(setA).catch(e => setErro(String(e.message)))
    api.receitas().then(setRec).catch(() => undefined)
  }, [id])

  if (erro) return <div className="aviso erro">{erro}</div>
  if (!a) return <div style={{ display: 'grid', gap: 14 }}><Esqueleto h={40} w="50%" /><Esqueleto h={220} /><Esqueleto h={300} /></div>

  const h = a.historico?.resumo
  const tem = (h?.consultas || 0) > 0
  const ant = a.anterior
  const reescritas = Object.values(a.reescritas || {})

  async function refazer() {
    if (!a?.dashboard.dashboard_id) return
    setRefazendo(true)
    try { const r = await api.iniciar(a.dashboard.dashboard_id, a.parametros.dias); irPara(`#/progresso/${r.trabalho}`) } finally { setRefazendo(false) }
  }

  return (
    <>
      <div className="cabecalho">
        <div>
          <div className="rot">Raio-X do dashboard</div>
          <h1>{a.dashboard.nome}</h1>
          <div className="meta">
            <span>{fmtData(a.criado_em)}</span>·<span>{a.modo === 'online' ? `histórico de ${a.parametros.dias} dias` : 'modo arquivo (.lvdash.json)'}</span>·
            <span title="As consultas rodam com o seu token (autorização do usuário)"><ShieldCheck size={13} style={{ verticalAlign: -2 }} /> {a.identidade?.obo ? 'como você' : 'como o app'}{a.identidade?.definicao_por === 'app' ? ' · definição lida pelo app' : ''}</span>·
            <span>{a.duracao_s}s</span>
            {a.dashboard.publicado === false && <span className="sev media">não publicado</span>}
          </div>
        </div>
        <div className="acoes">
          {a.dashboard.url && <a className="btn sec" href={a.dashboard.url} target="_blank" rel="noreferrer"><ExternalLink size={15} /> Abrir dashboard</a>}
          <a className="btn sec" href={`/api/analises/${a.id}/relatorio`} target="_blank" rel="noreferrer"><FileDown size={15} /> Relatório PDF</a>
          {a.modo === 'online' && <button className="btn sec" onClick={refazer} disabled={refazendo}><RefreshCw size={15} /> Analisar de novo</button>}
        </div>
      </div>

      <div className="card">
        <div className="painel-nota">
          <Anel nota={a.nota} />
          <div>
            <div className="subnotas">
              {([['Dashboard (lógica)', a.nota.dashboard, 'datasets, widgets e filtros'], ['Tabelas', a.nota.tabelas, 'organização física e tipos'],
                ['Consultas reais', a.nota.consultas, tem ? 'system.query.history' : 'sem amostra suficiente']] as const).map(([r, v, f]) => (
                <div className="subnota" key={r}><div className="r"><span>{r}</span><b>{v ?? '–'}</b></div>
                  <div className="barra"><i style={{ width: `${v ?? 0}%`, background: corNota(v) }} /></div><div className="mini" style={{ marginTop: 6 }}>{f}</div></div>
              ))}
            </div>
            <div className="contagem">
              {(['alta', 'media', 'baixa'] as Sev[]).map(s => <span key={s} className="linha-flex" style={{ gap: 6 }}><SevTag s={s} /> <b>{a.nota.contagem[s]}</b></span>)}
              {a.nota.teto_por_p95 != null && <span className="mini">· nota limitada a {a.nota.teto_por_p95} porque o p95 real é {fmtMs(h?.p95_total_ms)}</span>}
              {ant && <Delta antes={ant.nota.geral} depois={a.nota.geral} p95Antes={ant.p95_total_ms} p95Depois={h?.p95_total_ms} data={ant.criado_em} />}
            </div>
          </div>
        </div>
      </div>

      <div className="kpis">
        <Kpi v={a.estatica.datasets.length} l="datasets" f="definição do dashboard" />
        <Kpi v={a.estatica.total_consultas} l="consultas de widgets" f="disparadas ao abrir todas as páginas" alerta={a.estatica.total_consultas > 80} />
        <Kpi v={fmtMs(h?.p95_total_ms)} l="p95 do tempo de resposta" f={tem ? `p50 ${fmtMs(h?.p50_total_ms)} · ${a.parametros.dias} dias` : 'sem histórico'} alerta={(h?.p95_total_ms || 0) > 5000} />
        <Kpi v={fmtNum(h?.consultas)} l="consultas executadas" f={tem ? `${h?.usuarios} usuário(s) · ${h?.dias_com_uso} dia(s)` : 'system.query.history'} />
        <Kpi v={fmtPct(h?.pct_tempo_fila_capacidade)} l="tempo na fila do warehouse" f="espera por capacidade" alerta={(h?.pct_tempo_fila_capacidade || 0) > 0.1} />
        <Kpi v={h?.gb_lidos != null ? `${fmtDec(h.gb_lidos, 2)} GB` : '–'} l="lidos no período" f={`pruning ${fmtPct(h?.pct_pruning)} · cache ${fmtPct(h?.pct_cache_resultado)}`} />
      </div>

      <div className="abas" role="tablist">
        {([['raiox', 'Raio-X', a.estatica.datasets.length], ['achados', 'Achados e receitas', a.achados.length], ['tabelas', 'Tabelas', Object.keys(a.objetos || {}).length],
          ['consultas', 'Consultas reais', h?.consultas || 0], ['ia', 'Reescritas com IA', reescritas.length]] as [Aba, string, number][]).map(([k, r, n]) => (
          <button key={k} className={`aba ${aba === k ? 'ativa' : ''}`} onClick={() => setAba(k)} role="tab">{r}<span className="n">{n}</span></button>
        ))}
      </div>

      {aba === 'raiox' && <RaioX a={a} abrir={setDs} />}
      {aba === 'achados' && <Achados a={a} rec={rec} abrir={nome => { const d = a.estatica.datasets.find(x => x.nome === nome); if (d) setDs(d) }} />}
      {aba === 'tabelas' && <Tabelas a={a} />}
      {aba === 'consultas' && <Consultas a={a} />}
      {aba === 'ia' && (reescritas.length === 0
        ? <div className="card vazio"><Sparkles size={22} /><p>Nenhuma reescrita ainda. Abra um dataset na aba <b>Raio-X</b> e clique em <b>Reescrever com IA</b>.</p></div>
        : <div style={{ display: 'grid', gap: 22 }}>{reescritas.map(r => <div key={r.dataset}><h3 style={{ marginBottom: 8 }}>{r.dataset}</h3><ResultadoReescrita r={r} /></div>)}</div>)}

      {a.erros_de_coleta.length > 0 && (
        <details className="mini" style={{ marginTop: 22 }}><summary>{a.erros_de_coleta.length} item(ns) não coletado(s) (permissão ou recurso indisponível)</summary>
          <ul>{a.erros_de_coleta.slice(0, 40).map((e, i) => <li key={i}><b>{e.etapa}</b>: {e.erro}</li>)}</ul></details>
      )}
      {ds && <GavetaDataset a={a} ds={ds} onFechar={() => setDs(null)} onReescrito={(r: Reescrita) => setA({ ...a, reescritas: { ...(a.reescritas || {}), [r.dataset]: r } })} />}
    </>
  )
}

function Kpi({ v, l, f, alerta }: { v: string | number; l: string; f: string; alerta?: boolean }) {
  return <div className={`kpi ${alerta ? 'alerta' : ''}`}><div className="v">{v}</div><div className="l">{l}</div><div className="f">{f}</div></div>
}

function Delta({ antes, depois, p95Antes, p95Depois, data }: { antes: number; depois: number; p95Antes?: number | null; p95Depois?: number | null; data: string }) {
  const d = depois - antes
  const bom = d >= 0
  return (
    <span className={`delta ${bom ? 'bom' : 'ruim'}`} title={`comparado com a análise de ${fmtData(data)}`}>
      {bom ? <ArrowUpRight size={14} style={{ verticalAlign: -2 }} /> : <ArrowDownRight size={14} style={{ verticalAlign: -2 }} />}
      {d >= 0 ? '+' : ''}{d} pontos vs {fmtData(data)}{p95Antes != null && p95Depois != null ? ` · p95 ${fmtMs(p95Antes)} → ${fmtMs(p95Depois)}` : ''}
    </span>
  )
}

function RaioX({ a, abrir }: { a: TAnalise; abrir: (d: Dataset) => void }) {
  const tempo = a.historico?.tempo_por_dataset || {}
  const sevDs = (nome: string) => {
    const xs = a.achados.filter(x => x.dataset === nome)
    return xs.some(x => x.severidade === 'alta') ? 'alta' : xs.some(x => x.severidade === 'media') ? 'media' : xs.length ? 'baixa' : null
  }
  const ordenados = [...a.estatica.datasets].sort((x, y) => (tempo[y.nome]?.tempo_total_s || 0) - (tempo[x.nome]?.tempo_total_s || 0) || y.consultas_widgets - x.consultas_widgets)
  const paginas = a.estatica.paginas.filter(p => p.consultas > 0).map(p => ({ pagina: p.pagina, consultas: p.consultas, filtros: p.filtros }))
  return (
    <div className="grade-inicio">
      <div className="card">
        <h3>Datasets: onde o dashboard gasta</h3>
        <div className="sub">Ordenados pelo tempo real gasto. Clique para ver o SQL, os achados e reescrever com IA.</div>
        <table className="t">
          <thead><tr><th>Dataset</th><th className="num">Widgets</th><th className="num">CTEs</th><th className="num">Joins</th><th className="num">Window</th><th className="num">Tempo real</th><th></th></tr></thead>
          <tbody>{ordenados.map(d => { const s = sevDs(d.nome); return (
            <tr key={d.dataset} className="click" onClick={() => abrir(d)}>
              <td><b style={{ color: 'var(--navy)' }}>{d.nome}</b>{d.parametros.length > 0 && <span className="mini"> · parâmetros</span>}{d.conversoes.length > 0 && <span className="mini"> · conversões de tipo</span>}</td>
              <td className="num"><Calor v={d.consultas_widgets} limites={[6, 15]} /></td>
              <td className="num"><Calor v={d.n_ctes} limites={[3, 8]} /></td>
              <td className="num"><Calor v={d.n_joins} limites={[3, 8]} /></td>
              <td className="num"><Calor v={d.n_window_sql + d.n_window_dimensoes} limites={[2, 5]} /></td>
              <td className="num">{tempo[d.nome] ? fmtSeg(tempo[d.nome].tempo_total_s) : '–'}</td>
              <td>{s && <SevTag s={s as Sev} />}</td>
            </tr>) })}</tbody>
        </table>
      </div>
      <div className="card">
        <h3>Consultas por página</h3>
        <div className="sub">Cada widget e cada filtro é uma consulta ao abrir a página.</div>
        <ResponsiveContainer width="100%" height={Math.max(160, paginas.length * 38)}>
          <BarChart data={paginas} layout="vertical" margin={{ left: 10, right: 20 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" allowDecimals={false} />
            <YAxis type="category" dataKey="pagina" width={130} tick={{ fontSize: 12 }} />
            <Tooltip />
            <Bar dataKey="consultas" fill="#1B3139" radius={[0, 6, 6, 0]} name="consultas" />
          </BarChart>
        </ResponsiveContainer>
        {a.estatica.variaveis.length > 0 && <div className="mini">Variáveis de campo: {a.estatica.variaveis.join(', ')}</div>}
      </div>
    </div>
  )
}

function Achados({ a, rec, abrir }: { a: TAnalise; rec: Record<string, Receita>; abrir: (ds: string) => void }) {
  const [sev, setSev] = useState<Sev | 'todas'>('todas')
  const [cat, setCat] = useState<string>('todas')
  const [aberto, setAberto] = useState<number | null>(0)
  const lista = useMemo(() => a.achados.filter(x => (sev === 'todas' || x.severidade === sev) && (cat === 'todas' || x.categoria === cat)), [a, sev, cat])
  if (a.achados.length === 0) return <div className="card vazio"><ShieldCheck size={24} color="var(--green)" /><p>Nenhum achado. Este dashboard segue as boas práticas que o X-Ray verifica.</p></div>
  return (
    <>
      <div className="filtros-chips">
        {(['todas', 'alta', 'media', 'baixa'] as const).map(s => <button key={s} className={`chipf ${sev === s ? 'on' : ''}`} onClick={() => setSev(s)}>{s === 'todas' ? 'Todas' : s === 'media' ? 'Média' : s[0].toUpperCase() + s.slice(1)}</button>)}
        <span style={{ width: 12 }} />
        {['todas', 'dashboard', 'tabelas', 'consultas'].map(c => <button key={c} className={`chipf ${cat === c ? 'on' : ''}`} onClick={() => setCat(c)}>{c === 'todas' ? 'Todas as categorias' : c[0].toUpperCase() + c.slice(1)}</button>)}
      </div>
      {lista.map((x: Achado, i) => { const r = rec[x.regra]; return (
        <div key={i} className={`achado ${x.severidade}`}>
          <div className="topo-a" onClick={() => setAberto(aberto === i ? null : i)}>
            <SevTag s={x.severidade} /><h4>{x.titulo} <span className="mini" style={{ fontWeight: 400 }}>· {x.alvo}</span></h4><span className="regra">{x.regra}</span>
          </div>
          <p className="det">{x.detalhe}</p>
          {aberto === i && r && (
            <div className="receita">
              <div><div className="rot">Por que importa</div>{r.porque}</div>
              <div><div className="rot">Como corrigir</div><ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{r.como.map((c, k) => <li key={k}>{c}</li>)}</ul></div>
              {r.exemplo && <div><div className="rot">Exemplo</div><Codigo texto={r.exemplo} /></div>}
              <div className="linha-flex">
                {r.links.map(l => <a key={l.url} href={l.url} target="_blank" rel="noreferrer"><ExternalLink size={12} /> {l.rotulo}</a>)}
                {x.dataset && <button className="btn prim peq" style={{ marginLeft: 'auto' }} onClick={() => abrir(x.dataset!)}><Sparkles size={14} /> Reescrever {x.dataset} com IA</button>}
              </div>
            </div>
          )}
        </div>) })}
    </>
  )
}

function Tabelas({ a }: { a: TAnalise }) {
  const objs = Object.values(a.objetos || {})
  if (objs.length === 0) return <div className="card vazio">Nenhuma tabela identificada ou acessível.</div>
  const achadosT = (o: string) => a.achados.filter(x => x.categoria === 'tabelas' && x.alvo === o)
  return (
    <div className="card">
      <table className="t">
        <thead><tr><th>Objeto</th><th>Tipo</th><th className="num">GB</th><th className="num">Linhas</th><th className="num">Arquivos</th><th className="num">MB/arq.</th><th>Clustering</th><th>Último OPTIMIZE</th><th>Achados</th></tr></thead>
        <tbody>{objs.map(o => (
          <tr key={o.objeto}>
            <td><span className="mono" style={{ fontSize: 12 }}>{o.objeto}</span>{o.tabelas_origem?.length ? <div className="mini">origem: {o.tabelas_origem.join(', ')}</div> : null}
              {o.datas_como_texto?.length ? <div className="mini" style={{ color: 'var(--lava)' }}>datas como texto: {o.datas_como_texto.join(', ')}</div> : null}
              {o.numeros_como_texto?.length ? <div className="mini" style={{ color: 'var(--amber)' }}>números como texto: {o.numeros_como_texto.join(', ')}</div> : null}</td>
            <td>{o.tipo || <span className="mini">sem acesso</span>}</td>
            <td className="num">{o.tamanho_gb ?? '–'}</td><td className="num">{fmtNum(o.linhas)}</td><td className="num">{fmtNum(o.n_arquivos)}</td>
            <td className="num">{o.mb_por_arquivo ?? '–'}</td>
            <td>{(o.clustering?.length ? o.clustering : o.particao || []).join(', ') || '–'}</td>
            <td>{o.ultimo_optimize ? o.ultimo_optimize.slice(0, 10) : '–'}</td>
            <td>{achadosT(o.objeto).map((x, i) => <div key={i}><SevTag s={x.severidade} /> <span className="mini">{x.titulo}</span></div>)}</td>
          </tr>))}</tbody>
      </table>
    </div>
  )
}

function Consultas({ a }: { a: TAnalise }) {
  const h = a.historico
  const [abre, setAbre] = useState<string | null>(null)
  const indisponivel = a.erros_de_coleta.some(e => e.etapa.startsWith('query.history') && (e as { transitorio?: boolean }).transitorio)
  if (!h || !h.resumo?.consultas) return <div className="card vazio">{a.modo === 'arquivo' ? 'No modo arquivo não há histórico de consultas.'
    : indisponivel ? 'A tabela system.query.history está sincronizando neste momento. Rode a análise de novo em alguns minutos.'
    : 'Nenhuma consulta deste dashboard no período (ou sem acesso a system.query.history).'}</div>
  const dia = h.por_dia.map(d => ({ dia: String(d.dia).slice(5, 10), p95: (d.p95_ms || 0) / 1000, p50: (d.p50_ms || 0) / 1000, consultas: d.consultas }))
  const wh = a.warehouses[0]
  return (
    <div style={{ display: 'grid', gap: 18 }}>
      <div className="grade-2">
        <div className="card"><h3>Tempo de resposta por dia</h3><div className="sub">p50 e p95 em segundos · system.query.history</div>
          <ResponsiveContainer width="100%" height={220}><LineChart data={dia}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="dia" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} unit="s" /><Tooltip />
            <Line dataKey="p95" stroke="#FF3621" strokeWidth={2} dot={false} name="p95 (s)" /><Line dataKey="p50" stroke="#1B3139" strokeWidth={2} dot={false} name="p50 (s)" /></LineChart></ResponsiveContainer></div>
        <div className="card"><h3>Uso por hora do dia</h3><div className="sub">consultas e fila média (ms)</div>
          <ResponsiveContainer width="100%" height={220}><BarChart data={h.por_hora}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="hora" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip />
            <Bar dataKey="consultas" fill="#618794" name="consultas" /></BarChart></ResponsiveContainer></div>
      </div>
      {wh && <div className="aviso info"><div><b>Warehouse:</b> {wh.warehouse_name} · {wh.warehouse_type} · {wh.warehouse_size} · clusters {wh.min_clusters}–{wh.max_clusters} · auto stop {wh.auto_stop_minutes} min</div></div>}
      <div className="card">
        <h3>Formatos de consulta que mais consomem tempo</h3><div className="sub">Consultas iguais (sem os valores de filtro) agrupadas. Clique para ver o SQL.</div>
        <table className="t">
          <thead><tr><th>Dataset</th><th className="num">Execuções</th><th className="num">Tempo total</th><th className="num">Máx.</th><th className="num">GB lidos</th><th className="num">Cache</th><th className="num">Linhas (máx.)</th></tr></thead>
          <tbody>{h.top_formatos_por_tempo.map(g => (<Fragment key={g.grupo}>
            <tr className="click" onClick={() => setAbre(abre === g.grupo ? null : g.grupo)}>
              <td>{g.dataset || <span className="mini">não identificado</span>}</td><td className="num">{fmtNum(g.execucoes)}</td><td className="num">{fmtSeg(g.tempo_total_s)}</td>
              <td className="num">{fmtMs(g.max_ms)}</td><td className="num">{fmtDec(g.gb_lidos, 2)}</td><td className="num">{g.cache}</td><td className="num">{fmtNum(g.linhas_produzidas_max)}</td></tr>
            {abre === g.grupo && g.amostra_sql && <tr><td colSpan={7}><Codigo texto={g.amostra_sql} max={260} /></td></tr>}
          </Fragment>))}</tbody>
        </table>
      </div>
    </div>
  )
}
