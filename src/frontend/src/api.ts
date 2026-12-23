import { LANG, LOCALE } from './i18n'

export type Sev = 'alta' | 'media' | 'baixa'

export interface Achado {
  regra: string; severidade: Sev; categoria: 'dashboard' | 'tabelas' | 'consultas'; alvo: string
  titulo: string; titulo_en?: string; detalhe: string; detalhe_en?: string; dataset?: string | null; evidencia: Record<string, unknown>
}
export interface Nota {
  geral: number; faixa: 'saudavel' | 'atencao' | 'lento' | 'critico'; faixa_label: string; faixa_label_en?: string
  dashboard: number; tabelas: number | null; consultas: number | null; contagem: Record<Sev, number>; teto_por_p95?: number | null
}
export interface Dataset {
  dataset: string; nome: string; sql: string; n_ctes: number; n_joins: number; n_full_outer_join: number
  n_window_sql: number; n_window_dimensoes: number; n_collect_list_set: number; n_dimensoes: number; n_medidas: number
  parametros: { nome: string; tipo?: string; default?: unknown }[]; tabelas: string[]; consultas_widgets: number
  conversoes: string[]; dimensoes: { nome: string; expr: string }[]; medidas: { nome: string; expr: string }[]
}
export interface Pagina { pagina: string; tipo: string; widgets: number; consultas: number; filtros: number; consultas_por_dataset: Record<string, number> }
export interface Objeto {
  objeto: string; tipo: string | null; formato?: string | null; tamanho_gb?: number | null; n_arquivos?: number | null
  mb_por_arquivo?: number | null; particao?: string[]; clustering?: string[]; ultimo_optimize?: string | null
  escritas_por_dia?: number | null; linhas?: number | null; colunas_usadas?: string[]; datas_como_texto?: string[]
  numeros_como_texto?: string[]; usadas_sem_stats?: string[]; tabelas_origem?: string[]; usado_por?: string[]
  predictive_optimization_30d?: Record<string, unknown>
}
export interface ResumoHist {
  consultas: number; usuarios: number; dias_com_uso: number; com_erro_ou_cancelada: number; pct_cache_resultado: number | null
  p50_total_ms: number | null; p95_total_ms: number | null; max_total_ms: number | null; pct_tempo_fila_capacidade: number | null
  pct_tempo_subindo_compute: number | null; pct_tempo_compilacao: number | null; gb_lidos: number | null; pct_pruning: number | null
  gb_spill: number | null; tempo_total_s: number | null; warehouses: string[]
}
export interface Formato { grupo: string; dataset: string | null; execucoes: number; tempo_total_s: number; max_ms: number; gb_lidos: number; cache: number; linhas_produzidas_max: number; amostra_sql: string | null }
export interface Historico {
  resumo: ResumoHist | null; por_hora: { hora: number; consultas: number; p95_ms: number; fila_media_ms: number }[]
  por_dia: { dia: string; consultas: number; p50_ms: number; p95_ms: number }[]; top_formatos_por_tempo: Formato[]
  tempo_por_dataset: Record<string, { execucoes: number; tempo_total_s: number; max_ms: number }>; dias: number
}
export interface Reescrita {
  dataset: string; modelo: string; segundos: number; ddl_gold: string | null; sql_original: string
  proposta: {
    resumo?: string; estrategia?: string; dataset_sql?: string; metric_view_yaml?: string | null
    gold?: { nome?: string; select?: string; cluster_by?: string[]; atualizacao?: string } | null
    mudancas?: { o_que: string; por_que: string }[]; ganho_esperado?: string; riscos?: string[]; validar?: string[]
  }
  validacao: { gold_ok: boolean | null; gold_erro: string | null; dataset_ok: boolean | null; dataset_erro: string | null }
  tentativas: unknown[]
}
export interface ResumoAnalise { id: string; criado_em: string; nome: string; dashboard_id: string | null; modo: string; nota: Nota; p95_total_ms: number | null; consultas: number | null; n_achados: number; gb_lidos?: number | null; tempo_total_s?: number | null }
export interface Analise {
  id: string; modo: 'online' | 'arquivo'; usuario: string; criado_em: string; duracao_s: number
  parametros: { dias: number; warehouse_analise: string }; identidade?: { obo?: boolean; definicao_por?: string }
  dashboard: { dashboard_id: string | null; nome: string; caminho?: string; url?: string; publicado?: boolean | null; warehouse_id?: string; agendamentos?: { cron: string; fuso: string; pausado: string }[] }
  estatica: { datasets: Dataset[]; paginas: Pagina[]; total_consultas: number; tabelas_lidas_por_datasets: Record<string, string[]>; variaveis: string[] }
  objetos: Record<string, Objeto>; historico: Historico | null
  warehouses: { warehouse_id: string; warehouse_name: string; warehouse_type: string; warehouse_size: string; min_clusters: number; max_clusters: number; auto_stop_minutes: number }[]
  achados: Achado[]; nota: Nota; erros_de_coleta: { etapa: string; erro: string; erro_en?: string }[]
  reescritas?: Record<string, Reescrita>; anterior?: ResumoAnalise | null
}
export interface Receita {
  titulo: string; titulo_en?: string; porque: string; porque_en?: string; como: string[]; como_en?: string[]
  exemplo?: string; links: { rotulo: string; rotulo_en?: string; url: string }[]
}
export interface Etapa { id: string; rotulo: string; rotulo_en?: string; status: 'pendente' | 'rodando' | 'ok' | 'pulado' | 'erro'; detalhe: string; detalhe_en?: string; fracao: number; segundos?: number }
export interface Trabalho { status: 'rodando' | 'ok' | 'erro'; erro: string | null; etapas: Etapa[]; resultado_id?: string | null; reescrita?: Reescrita | null }
export interface DashboardItem { dashboard_id: string; nome: string; caminho: string; atualizado_em: string }
export interface Quem { email: string; obo: boolean; definicao_por: string; warehouse_id: string; llm: string }

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status}`
    try { const b = await r.json(); msg = b.detail || msg } catch { /* sem corpo */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

// Todas as rotas recebem o idioma da tela: as respostas da IA e do relatório saem nele.
const u = (caminho: string) => `${caminho}${caminho.includes('?') ? '&' : '?'}lang=${LANG}`

export const api = {
  quem: () => fetch(u('/api/whoami')).then(r => j<Quem>(r)),
  dashboards: () => fetch(u('/api/dashboards')).then(r => j<{ itens: DashboardItem[]; completo: boolean }>(r)),
  historico: () => fetch(u('/api/analises')).then(r => j<{ itens: ResumoAnalise[] }>(r)),
  receitas: () => fetch(u('/api/receitas')).then(r => j<Record<string, Receita>>(r)),
  analise: (id: string) => fetch(u(`/api/analises/${id}`)).then(r => j<Analise>(r)),
  trabalho: (k: string) => fetch(u(`/api/trabalhos/${k}`)).then(r => j<Trabalho>(r)),
  iniciar: (dashboard: string, dias: number) => fetch(u('/api/analises'), {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ dashboard, dias }),
  }).then(r => j<{ trabalho: string }>(r)),
  enviarArquivo: (f: File, perfilar: boolean) => {
    const fd = new FormData(); fd.append('arquivo', f); fd.append('perfilar_tabelas', perfilar ? 'sim' : 'nao')
    return fetch(u('/api/analises/arquivo'), { method: 'POST', body: fd }).then(r => j<{ trabalho: string }>(r))
  },
  reescrever: (id: string, dataset: string) => fetch(u(`/api/analises/${id}/reescrever`), {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ dataset, lang: LANG }),
  }).then(r => j<{ trabalho: string }>(r)),
  relatorio: (id: string) => u(`/api/analises/${id}/relatorio`),
}

export const fmtMs = (v?: number | null) => v == null ? '–' : v >= 1000 ? `${(v / 1000).toLocaleString(LOCALE(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s` : `${Math.round(v)} ms`
export const fmtPct = (v?: number | null) => v == null ? '–' : `${Math.round(v * 100)}%`
export const fmtNum = (v?: number | null) => v == null ? '–' : v.toLocaleString(LOCALE())
export const fmtDec = (v?: number | null, casas = 1) => v == null ? '–' : v.toLocaleString(LOCALE(), { maximumFractionDigits: casas })
export const fmtSeg = (v?: number | null) => v == null ? '–' : `${fmtDec(v, v >= 100 ? 0 : 1)} s`
export const fmtData = (s?: string) => s ? new Date(s).toLocaleString(LOCALE(), { dateStyle: 'short', timeStyle: 'short' }) : '–'
export const SEV_LABEL_PT: Record<Sev, string> = { alta: 'Alta', media: 'Média', baixa: 'Baixa' }
export const SEV_LABEL_EN: Record<Sev, string> = { alta: 'High', media: 'Medium', baixa: 'Low' }
export const sevLabel = (s: Sev) => (LANG === 'en' ? SEV_LABEL_EN : SEV_LABEL_PT)[s]
