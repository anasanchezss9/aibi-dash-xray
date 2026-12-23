import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import type { Nota, Sev } from '../api'
import { sevLabel } from '../api'
import { useI18n } from '../i18n'

export const COR_FAIXA: Record<string, string> = { saudavel: '#00A972', atencao: '#D98E00', lento: '#F2711C', critico: '#FF3621' }

export function corNota(v: number | null | undefined) {
  if (v == null) return '#C9C6C0'
  return v >= 85 ? COR_FAIXA.saudavel : v >= 70 ? COR_FAIXA.atencao : v >= 50 ? COR_FAIXA.lento : COR_FAIXA.critico
}

export function Anel({ nota }: { nota: Nota }) {
  const { lang, t } = useI18n()
  const r = 88, c = 2 * Math.PI * r, frac = Math.max(0, Math.min(1, nota.geral / 100))
  const rotulo = lang === 'en' ? (nota.faixa_label_en || nota.faixa_label) : nota.faixa_label
  return (
    <div className="anel" aria-label={t(`Nota ${nota.geral} de 100`, `Score ${nota.geral} out of 100`)}>
      <svg width="210" height="210" viewBox="0 0 210 210">
        <circle cx="105" cy="105" r={r} fill="none" stroke="#EEEDE9" strokeWidth="16" />
        <circle cx="105" cy="105" r={r} fill="none" stroke={COR_FAIXA[nota.faixa]} strokeWidth="16" strokeLinecap="round"
          strokeDasharray={`${c * frac} ${c}`} transform="rotate(-90 105 105)" style={{ transition: 'stroke-dasharray 1s ease' }} />
      </svg>
      <div className="centro"><b>{nota.geral}</b><span className={`c-${nota.faixa}`}>{rotulo}</span><span className="mini">{t('de 100', 'out of 100')}</span></div>
    </div>
  )
}

export function SevTag({ s }: { s: Sev }) {
  return <span className={`sev ${s}`}>{sevLabel(s)}</span>
}

export function NotaPill({ n }: { n: Nota }) {
  const { lang } = useI18n()
  const rotulo = lang === 'en' ? (n.faixa_label_en || n.faixa_label) : n.faixa_label
  return <span className={`nota-pill f-${n.faixa}`} title={rotulo}>{n.geral}</span>
}

export function Codigo({ texto, max }: { texto: string; max?: number }) {
  const { t } = useI18n()
  const [ok, setOk] = useState(false)
  return (
    <div className="caixa-codigo">
      <pre className="codigo" style={max ? { maxHeight: max } : undefined}>{texto}</pre>
      <button className="copiar" onClick={() => { navigator.clipboard.writeText(texto); setOk(true); setTimeout(() => setOk(false), 1500) }}>
        {ok ? <><Check size={11} /> {t('copiado', 'copied')}</> : <><Copy size={11} /> {t('copiar', 'copy')}</>}
      </button>
    </div>
  )
}

export function Calor({ v, limites }: { v: number; limites: [number, number] }) {
  const cor = v >= limites[1] ? '#FF3621' : v >= limites[0] ? '#D98E00' : v > 0 ? '#618794' : '#C9C6C0'
  return <span className="calor" style={{ background: `${cor}1f`, color: cor }}>{v}</span>
}

export function Esqueleto({ h = 18, w = '100%' }: { h?: number; w?: number | string }) {
  return <div className="sk" style={{ height: h, width: w }} />
}
