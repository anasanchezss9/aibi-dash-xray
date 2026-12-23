[English](README.md) · [Português](README_pt.md)

# AI/BI Dash X-Ray

> Raio-x de performance para dashboards AI/BI da Databricks: o que está lento, por quê e como corrigir, no dashboard e
> nas tabelas que ele usa, com receitas, exemplo de código e reescrita dos datasets por IA.
>
> *Performance X-ray for Databricks AI/BI dashboards: what is slow, why, and how to fix it — in the dashboard logic and
> in the tables behind it — with fix recipes, code examples and AI-assisted dataset rewrites validated with EXPLAIN.*

![Raio-X de um dashboard](docs/img/01-raio-x.png)

## Por que existe

Em migrações de Power BI ou Tableau para AI/BI, é comum ouvir "lá era rápido, aqui cada filtro demora". Quase nunca é o
volume de dados:

- o SQL do BI antigo vira dataset, e cada widget refaz CTEs, joins, deduplicações e window functions do zero;
- datas e números chegam como texto e são convertidos linha a linha, o que impede o data skipping;
- a mesma lógica aparece copiada em vários datasets;
- as tabelas têm milhares de arquivos pequenos e nenhum clustering.

O X-Ray transforma esse diagnóstico, hoje manual, num processo de minutos.

## O que ele faz

| | |
|---|---|
| **Nota de 0 a 100** | Subnotas de lógica, tabelas e consultas reais. A nota é limitada pelo p95 real, para que um dashboard lento nunca saia como "saudável". |
| **Raio-X** | Datasets ordenados pelo tempo real gasto (CTEs, joins, window functions, consultas de widgets) e consultas por página. |
| **Achados e receitas** | 30 regras (D = lógica, T = tabelas, Q = consultas reais), cada uma com o porquê, como corrigir, exemplo de código e links da documentação. |
| **Tabelas** | Resolve views e metric views até a origem: tamanho, arquivos, clustering, último OPTIMIZE, datas e números guardados como texto, colunas sem estatística. |
| **Consultas reais** | `system.query.history`: p50 e p95 por dia, uso por hora, fila no warehouse, compilação, pruning, cache e os formatos de consulta que mais pesam, associados a cada dataset. |
| **Reescrita com IA** | Propõe a tabela gold, o novo SQL do dataset e a metric view. Valida com `EXPLAIN`, embutindo a gold como CTE, sem criar nada, e devolve o erro ao modelo para uma correção. |
| **Relatório e histórico** | Relatório para imprimir em PDF e histórico de análises para acompanhar o antes e depois. |
| **Modo offline** | Envie só o `.lvdash.json` exportado: a lógica do dashboard já basta para o diagnóstico. |

![Achado com receita](docs/img/02-achado-receita.png)

![Reescrita com IA validada com EXPLAIN](docs/img/03-reescrita-ia.png)

A interface abre em inglês por padrão. Use o seletor **EN | PT** no topo para trocar o idioma; a escolha fica guardada no
navegador, e `?lang=pt` ou `?lang=en` na URL escolhe direto. A reescrita com IA e o relatório PDF seguem o idioma escolhido.

## Segurança e privacidade

- **Só leitura e só metadados.** Nenhuma tabela, view ou dashboard é alterado, e nenhuma linha de dado de negócio é lida.
- **Com a identidade de quem usa.** O app usa autorização do usuário (escopos `sql` e `workspace.workspace`). A
  definição do dashboard é exportada como arquivo `.lvdash.json` com o token da pessoa, e as consultas de metadados
  (`information_schema`, `DESCRIBE DETAIL/HISTORY`, `system.query.history`, `EXPLAIN`) também rodam com esse token.
  Cada pessoa só analisa o que já pode ver.
- O service principal do app só chama a Foundation Model API e grava o histórico de análises num Volume.
- O LLM recebe só metadados (SQL, dimensões, medidas, achados, perfil das tabelas e tempos).

## Como rodar

Pré-requisitos: Databricks CLI ≥ 0.250 autenticado, um SQL warehouse (serverless recomendado), um endpoint da
Foundation Model API e um Volume para o histórico.

```bash
cd src
# 1. Volume do histórico (uma vez)
#    CREATE VOLUME <catalogo>.<schema>.historico;
# 2. Ajuste XRAY_VOLUME em app/app.yaml para /Volumes/<catalogo>/<schema>/historico
# 3. Frontend
(cd frontend && npm install && npm run build)
# 4. Deploy
databricks bundle deploy -t dev -p <perfil> --var warehouse_id=<id> --var volume=<catalogo>.<schema>.historico
python install/pos_deploy.py --profile <perfil> --volume <catalogo>.<schema>.historico
databricks bundle run aibi_dash_xray -t dev -p <perfil>
```

Para ler o histórico de consultas, a pessoa precisa de `SELECT` em `system.query.history`. O texto das consultas
(`statement_text`) só aparece para account admins e membros do grupo `databricks_pii_access`; sem isso, as métricas
continuam disponíveis, mas a associação de cada consulta ao dataset fica limitada.

### Demo com dados sintéticos

A pasta `src/demo` cria um painel de manufatura fictício em duas versões: uma **lenta**, com os antipadrões mais comuns
em campo, e uma **otimizada**, lendo tabelas gold.

```bash
python demo/rodar_sql.py <perfil> <warehouse> demo/dados_sinteticos.sql <catalogo>.<schema>
python demo/criar_dashboards.py <perfil> <warehouse> <catalogo>.<schema> /Workspace/Shared/aibi-dash-xray/demo
```

### Sem app: o notebook

`src/notebook/avaliar_dashboards_aibi.py` aplica as mesmas regras num notebook (compute serverless), para ambientes
que não podem instalar apps. Ele gera um JSON com os metadados e os achados.

### Na esteira de CI

O motor (`src/app/xray`) não depende do FastAPI. `estatica.analise_estatica(definicao)` e `regras.gerar_achados(...)`
podem rodar como checagem antes de publicar um dashboard.

```bash
cd src && python -m pytest -q tests/test_motor.py
```

## Arquitetura

- **Backend:** FastAPI (`src/app`), com o motor em `src/app/xray`:
  - `estatica`: lógica do dashboard;
  - `coleta`: metadados e histórico, em paralelo;
  - `regras`: achados, receitas e nota;
  - `ia`: reescrita e validação;
  - `store`: histórico no Volume.
- **Frontend:** React + Vite + TypeScript (`src/frontend`), compilado para `src/app/static`.
- **Deploy:** Databricks Asset Bundle (`src/databricks.yml`, `src/resources`).

## Armadilhas que custaram tempo

- **A API de dashboards (Lakeview) não aceita o token de autorização do usuário** com os escopos disponíveis. A saída
  foi ler o dashboard como arquivo do workspace (`workspace.export` do `.lvdash.json`), o que ainda aplica a permissão
  da pessoa. Na listagem, cada objeto `DASHBOARD` traz `resource_id` = `dashboard_id`.
- **`system.query.history` é da conta toda.** Filtre por `workspace_id` e rode as consultas em paralelo. A ingestão pode
  atrasar horas e, às vezes, responde `DELTA_SHARING_PROVISIONING_STATE_NOT_ACTIVE` enquanto ressincroniza; o app tenta
  de novo e avisa.
- **Datasets com dimensões e medidas viram uma view temporária** (`temp_mv__<id>`), e os widgets consultam essa view, não
  as tabelas. Para atribuir o tempo ao dataset certo, mapeie cada `temp_mv__` pela consulta que a cria. Datasets que
  começam com o mesmo bloco de SQL se distinguem pelo final do SQL.
- **Datasets ligados direto a uma metric view** vêm só com `asset_name`, sem SQL.
- **Medidas de janela de metric views são calculadas depois dos filtros.** Trocar um acumulado feito com
  `SUM() OVER()` numa dimensão por uma medida de janela pode mudar o número exibido, se o acumulado atual ignora os
  filtros comuns.
- **Alguns modelos da Foundation Model API não aceitam `temperature`.**

## Ressalvas

- Projeto de exemplo, sem suporte oficial. Revise antes de usar em produção.
- As propostas da IA são validadas só quanto à compilação (`EXPLAIN`). A equivalência de resultado deve ser conferida
  com a lista "validar antes de aplicar" de cada proposta.
- As imagens e a demo usam dados sintéticos.
