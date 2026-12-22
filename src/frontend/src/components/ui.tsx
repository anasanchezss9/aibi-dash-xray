import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import type { Nota, Sev } from '../api'
import { SEV_LABEL } from '../api'

export const COR_FAIXA: Record<string, string> = { saudavel: '#00A972', atencao: '#D98E00', lento: '#F2711C', critico: '#FF3621' }

export function corNota(v: number | null | undefined) {
  if (v == null) return '#C9C6C0'
  return v >= 85 ? COR_FAIXA.saudavel : v >= 70 ? COR_FAIXA.atencao : v >= 50 ? COR_FAIXA.lento : COR_FAIXA.critico
}

export function Anel({ nota }: { nota: Nota }) {
  const r = 88, c = 2 * Math.PI * r, frac = Math.max(0, Math.min(1, nota.geral / 100))
  return (
    <div className="anel" aria-label={`Nota ${nota.geral} de 100`}>
      <svg width="210" height="210" viewBox="0 0 210 210">
        <circle cx="105" cy="105" r={r} fill="none" stroke="#EEEDE9" strokeWidth="16" />
        <circle cx="105" cy="105" r={r} fill="none" stroke={COR_FAIXA[nota.faixa]} strokeWidth="16" strokeLinecap="round"
          strokeDasharray={`${c * frac} ${c}`} transform="rotate(-90 105 105)" style={{ transition: 'stroke-dasharray 1s ease' }} />
      </svg>
      <div className="centro"><b>{nota.geral}</b><span className={`c-${nota.faixa}`}>{nota.faixa_label}</span><span className="mini">de 100</span></div>
    </div>
  )
}

export function SevTag({ s }: { s: Sev }) {
  return <span className={`sev ${s}`}>{SEV_LABEL[s]}</span>
}

export function NotaPill({ n }: { n: Nota }) {
  return <span className={`nota-pill f-${n.faixa}`} title={n.faixa_label}>{n.geral}</span>
}

export function Codigo({ texto, max }: { texto: string; max?: number }) {
  const [ok, setOk] = useState(false)
  return (
    <div className="caixa-codigo">
      <pre className="codigo" style={max ? { maxHeight: max } : undefined}>{texto}</pre>
      <button className="copiar" onClick={() => { navigator.clipboard.writeText(texto); setOk(true); setTimeout(() => setOk(false), 1500) }}>
        {ok ? <><Check size={11} /> copiado</> : <><Copy size={11} /> copiar</>}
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
