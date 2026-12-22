"""Histórico de análises num Volume do Unity Catalog (arquivos JSON), gravado pelo service principal do app.

Estrutura: <volume>/analises/<id>.json (completo) e <volume>/indice/<id>.json (resumo para a lista).
Cada pessoa vê só as próprias análises (filtro pelo e-mail).
"""

from __future__ import annotations

import io
import json
import threading

from databricks.sdk import WorkspaceClient


class Store:
    def __init__(self, w_app: WorkspaceClient, volume_path: str):
        self.w = w_app
        self.base = volume_path.rstrip("/")
        self._cache_indice: dict = {}
        self._lock = threading.Lock()
        self.memoria: dict = {}  # fallback se o Volume não estiver acessível

    def _put(self, caminho: str, obj) -> None:
        dados = json.dumps(obj, ensure_ascii=False, default=str).encode()
        self.w.files.upload(f"{self.base}/{caminho}", io.BytesIO(dados), overwrite=True)

    def _get(self, caminho: str):
        r = self.w.files.download(f"{self.base}/{caminho}")
        return json.loads(r.contents.read())

    @staticmethod
    def resumo(a: dict) -> dict:
        d = a.get("dashboard") or {}
        h = ((a.get("historico") or {}).get("resumo") or {})
        return {"id": a["id"], "usuario": a["usuario"], "criado_em": a["criado_em"], "modo": a["modo"],
                "dashboard_id": d.get("dashboard_id"), "nome": d.get("nome"), "nota": a["nota"],
                "p95_total_ms": h.get("p95_total_ms"), "consultas": h.get("consultas"),
                "gb_lidos": h.get("gb_lidos"), "tempo_total_s": h.get("tempo_total_s"),
                "n_achados": len(a.get("achados") or [])}

    def salvar(self, a: dict) -> None:
        r = self.resumo(a)
        try:
            self._put(f"analises/{a['id']}.json", a)
            self._put(f"indice/{a['id']}.json", r)
        except Exception as e:  # noqa: BLE001
            print(f"[store] gravação no Volume falhou, mantendo em memória: {e}")
        with self._lock:
            self.memoria[a["id"]] = a
            self._cache_indice[a["id"]] = r

    def salvar_reescrita(self, analise_id: str, dataset: str, rees: dict) -> None:
        a = self.obter(analise_id)
        if not a:
            return
        a.setdefault("reescritas", {})[dataset] = rees
        self.salvar(a)

    def obter(self, analise_id: str) -> dict | None:
        if analise_id in self.memoria:
            return self.memoria[analise_id]
        try:
            a = self._get(f"analises/{analise_id}.json")
            self.memoria[analise_id] = a
            return a
        except Exception:  # noqa: BLE001
            return None

    def listar(self, usuario: str) -> list:
        try:
            presentes = set()
            for f in self.w.files.list_directory_contents(f"{self.base}/indice"):
                aid = f.name.removesuffix(".json") if f.name else None
                if not aid:
                    continue
                presentes.add(aid)
                if aid not in self._cache_indice:
                    try:
                        self._cache_indice[aid] = self._get(f"indice/{f.name}")
                    except Exception:  # noqa: BLE001
                        pass
            with self._lock:  # o Volume é a fonte da verdade: some da lista o que foi apagado lá
                for aid in [k for k in self._cache_indice if k not in presentes]:
                    self._cache_indice.pop(aid, None)
                    self.memoria.pop(aid, None)
        except Exception as e:  # noqa: BLE001
            print(f"[store] listagem falhou: {e}")
        itens = [r for r in self._cache_indice.values() if r.get("usuario") == usuario]
        return sorted(itens, key=lambda r: r["criado_em"], reverse=True)

    def anterior(self, usuario: str, dashboard_id: str | None, antes_de: str) -> dict | None:
        if not dashboard_id:
            return None
        for r in self.listar(usuario):
            if r.get("dashboard_id") == dashboard_id and r["criado_em"] < antes_de:
                return r
        return None
