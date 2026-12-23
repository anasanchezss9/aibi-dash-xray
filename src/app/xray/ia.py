"""Reescrita de datasets com IA (Foundation Model API).

O modelo recebe só metadados: o SQL do dataset, dimensões e medidas, os achados e o perfil das tabelas
(tipos, tamanho, clustering, tempos de consulta). Nunca linhas de dados. A proposta é validada com
EXPLAIN no warehouse (nada é executado nem criado); se não compilar, o erro volta ao modelo uma vez.
"""

from __future__ import annotations

import json
import re
import time

from databricks.sdk import WorkspaceClient

from .sql import Executor

SISTEMA = """Você é especialista em performance de dashboards AI/BI da Databricks (Databricks SQL, Delta, liquid clustering,
materialized views, metric views do Unity Catalog). Você recebe a definição de UM dataset de um dashboard e métricas do
ambiente (sem dados de negócio) e propõe uma versão otimizada.

Princípios (do cookbook de performance sub-segundo):
- A transformação pesada (CTEs, joins, deduplicação, window functions, conversões de tipo) sai do dataset e vai para uma
  tabela gold atualizada na carga; o dataset só filtra e agrega a gold, na granularidade dos gráficos.
- Datas como DATE/TIMESTAMP e números como DOUBLE/DECIMAL na gold; filtros sobre a coluna pura (sem função em volta).
- CLUSTER BY nas colunas mais filtradas (data e a principal dimensão de filtro).
- Filtros de data relativos (CURRENT_DATE) ficam no dataset, não na gold.
- Se o dataset já é simples (SELECT sobre tabela agregada), não invente gold: proponha só os ajustes necessários
  (por exemplo, window measures numa metric view, filtros de tabela pequena, remover parâmetros).
- Preserve o resultado: mesmas colunas de saída com os mesmos nomes, mesma regra de negócio.
- Use apenas tabelas e colunas que aparecem no SQL original. Não invente colunas.
- SQL compatível com Databricks SQL. Não use parâmetros (:nome) no SQL proposto, use os valores padrão informados.
- Window functions (OVER) em dimensões ou no SQL do dataset: tire do dataset. Pré-calcule totais e acumulados na gold, no grão
  dos gráficos (ex.: mês × empresa × região), e troque as medidas por somas/razões dessas colunas. O dataset_sql final não
  deve ter OVER(), CTEs pesadas nem conversões de tipo.
- O dataset_sql deve referenciar só tabelas que já existem ou a gold proposta em "gold". Nunca referencie a metric view
  proposta: ela é uma evolução opcional, ainda não existe no ambiente.
- metric_view_yaml, quando fizer sentido: use "version: 1.1", "source" apontando para a gold (ou a tabela original),
  "dimensions" e "measures"; medidas acumuladas com "window: [{order: <dimensão de data>, range: cumulative}]".
- O "resumo" descreve o problema e a proposta para quem vai ler, nunca o processo de validação ou tentativas anteriores.
- Escreva TODOS os textos livres (resumo, mudancas, ganho_esperado, riscos, validar, gold.atualizacao) <<IDIOMA>>.

Responda SOMENTE um JSON válido, sem markdown, com as chaves:
{"resumo": "2 a 3 frases <<IDIOMA>> sobre o problema e a proposta",
 "estrategia": "gold_table" | "simplificar_dataset" | "metric_view" | "ja_otimizado",
 "gold": {"nome": "<catalogo>.<schema>.<tabela>", "select": "SELECT ... (sem CREATE)", "cluster_by": ["col"], "atualizacao": "quando/como atualizar"} ou null,
 "dataset_sql": "novo SQL do dataset (se usar a gold, referencie pelo mesmo nome de gold.nome)",
 "metric_view_yaml": "YAML de metric view (opcional) ou null",
 "mudancas": [{"o_que": "...", "por_que": "..."}],
 "ganho_esperado": "frase curta e honesta (sem números inventados)",
 "riscos": ["..."], "validar": ["o que conferir antes de aplicar"]}"""


IDIOMAS = {"en": "in English", "pt": "em português"}


def sistema(lang: str = "en") -> str:
    return SISTEMA.replace("<<IDIOMA>>", IDIOMAS.get(lang, IDIOMAS["en"]))


def _json(texto: str) -> dict:
    body = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", (texto or "").strip())
    ini, fim = body.find("{"), body.rfind("}")
    if ini < 0 or fim < 0:
        raise ValueError("resposta sem JSON")
    return json.loads(body[ini: fim + 1])


class Reescritor:
    def __init__(self, w_llm: WorkspaceClient, endpoint: str, ex: Executor):
        self.w, self.endpoint, self.ex = w_llm, endpoint, ex

    def _llm(self, mensagens: list, max_tokens: int = 14000) -> str:
        r = self.w.api_client.do("POST", f"/serving-endpoints/{self.endpoint}/invocations",
                                 body={"messages": mensagens, "max_tokens": max_tokens})
        ch = (r or {}).get("choices") or []
        conteudo = ch[0]["message"]["content"] if ch else ""
        if isinstance(conteudo, list):  # alguns modelos devolvem blocos
            conteudo = "".join(b.get("text", "") for b in conteudo if isinstance(b, dict))
        return conteudo

    @staticmethod
    def contexto(ds: dict, achados: list, objetos: dict, hist: dict | None, lang: str = "en") -> dict:
        tabelas = {}
        for t in ds["tabelas"]:
            o = objetos.get(t) or {}
            tabelas[t] = {k: o.get(k) for k in ("tipo", "formato", "tamanho_gb", "linhas", "n_arquivos", "particao", "clustering",
                                                 "colunas_usadas", "datas_como_texto", "numeros_como_texto", "escritas_por_dia",
                                                 "tabelas_origem") if o.get(k) not in (None, [], {})}
        uso = ((hist or {}).get("tempo_por_dataset") or {}).get(ds["nome"])
        return {
            "dataset": ds["nome"], "catalogo_padrao": ds.get("catalogo"), "schema_padrao": ds.get("schema"),
            "sql": ds["sql"][:14000], "dimensoes": ds["dimensoes"][:60], "medidas": ds["medidas"][:80],
            "filtro_do_dataset": ds.get("filtro"), "parametros": ds["parametros"],
            "consultas_de_widgets": ds["consultas_widgets"], "uso_real_30d": uso,
            "achados": [{"regra": a["regra"], "titulo": a["titulo_en" if lang == "en" else "titulo"],
                         "detalhe": a["detalhe_en" if lang == "en" else "detalhe"]} for a in achados if a.get("dataset") == ds["nome"]
                        or (a["categoria"] == "tabelas" and a["alvo"] in ds["tabelas"])],
            "tabelas": tabelas,
        }

    @staticmethod
    def _sem_parametros(sql: str, params: list) -> str:
        for p in params or []:
            nome, dflt = p.get("nome"), p.get("default")
            if not nome:
                continue
            val = "NULL" if dflt in (None, "") else (str(dflt) if re.fullmatch(r"-?\d+(\.\d+)?|'.*'|[a-z_]+\(\)", str(dflt), re.I) else f"'{dflt}'")
            sql = re.sub(rf":{re.escape(nome)}\b", val, sql)
        return sql

    def validar(self, prop: dict, params: list) -> dict:
        """EXPLAIN do SQL proposto. Com gold, ela entra como CTE para validar sem criar nada."""
        res = {"gold_ok": None, "gold_erro": None, "dataset_ok": None, "dataset_erro": None}
        gold = prop.get("gold") or None
        sql_ds = self._sem_parametros(prop.get("dataset_sql") or "", params)
        if gold and gold.get("select"):
            ok, err = self.ex.explain(gold["select"])
            res.update(gold_ok=ok, gold_erro=err or None)
            if sql_ds and ok:
                nome = gold.get("nome") or "gold"
                alias = "__gold_proposta"
                padrao = re.compile(r"`?" + r"`?\.`?".join(map(re.escape, nome.split("."))) + r"`?", re.I)
                corpo = padrao.sub(alias, sql_ds)
                if re.match(r"\s*WITH\b", corpo, re.I):
                    teste = re.sub(r"^\s*WITH\b", f"WITH {alias} AS ({gold['select']}),", corpo, count=1, flags=re.I)
                else:
                    teste = f"WITH {alias} AS ({gold['select']})\n{corpo}"
                ok2, err2 = self.ex.explain(teste)
                res.update(dataset_ok=ok2, dataset_erro=err2 or None)
        elif sql_ds:
            ok, err = self.ex.explain(sql_ds)
            res.update(dataset_ok=ok, dataset_erro=err or None)
        return res

    def reescrever(self, ds: dict, achados: list, objetos: dict, hist: dict | None, lang: str = "en") -> dict:
        ctx = self.contexto(ds, achados, objetos, hist, lang)
        msgs = [{"role": "system", "content": sistema(lang)},
                {"role": "user", "content": "Dataset e contexto (JSON):\n" + json.dumps(ctx, ensure_ascii=False, default=str)}]
        t0 = time.time()
        tentativas = []
        prop: dict = {}
        val: dict = {}
        for tentativa in range(2):
            texto = self._llm(msgs)
            try:
                prop = _json(texto)
            except (ValueError, json.JSONDecodeError) as e:
                tentativas.append({"tentativa": tentativa + 1, "erro": f"JSON inválido: {e}"})
                msgs += [{"role": "assistant", "content": texto[:4000]},
                         {"role": "user", "content": "A resposta não era um JSON válido. Responda só o JSON pedido."}]
                continue
            val = self.validar(prop, ds["parametros"])
            erros = [v for k, v in val.items() if k.endswith("_erro") and v]
            tentativas.append({"tentativa": tentativa + 1, "validacao": val})
            if not erros:
                break
            msgs += [{"role": "assistant", "content": json.dumps(prop, ensure_ascii=False)[:12000]},
                     {"role": "user", "content": "O EXPLAIN no Databricks SQL falhou com:\n" + "\n".join(erros)[:3000]
                      + "\nCorrija e devolva o JSON completo novamente. O resumo deve falar da proposta, não deste erro."}]
        gold = prop.get("gold") or None
        ddl = None
        if gold and gold.get("select"):
            cb = gold.get("cluster_by") or []
            ddl = (f"CREATE OR REPLACE TABLE {gold.get('nome', '<catalogo>.<schema>.<tabela_gold>')}\n"
                   + (f"CLUSTER BY ({', '.join(cb)})\n" if cb else "") + "AS\n" + gold["select"].strip())
        return {"dataset": ds["nome"], "modelo": self.endpoint, "segundos": round(time.time() - t0, 1),
                "proposta": prop, "ddl_gold": ddl, "validacao": val, "tentativas": tentativas,
                "sql_original": ds["sql"]}
