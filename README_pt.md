# Dashboards AI/BI lentos · por que estão lentos, e o que corrigir

Um dashboard que era rápido no Power BI ou no Tableau costuma ficar lento depois da migração para AI/BI, e cada
filtro leva segundos. A causa quase nunca é o volume de dados: o SQL antigo do BI vira um dataset que cada widget
recalcula, datas e números chegam como texto, a mesma lógica é copiada entre datasets, e as tabelas têm muitos
arquivos pequenos. Hoje um especialista descobre isso na mão, lendo SQL e o histórico de consultas.

O X-Ray transforma esse diagnóstico em um processo de minutos. Ele lê a lógica do dashboard, o perfil físico das
tabelas que ele usa e as consultas reais em `system.query.history`, e dá uma nota de 0 a 100 com 30 regras, cada uma
com uma receita de correção. A nota é limitada pelo p95 real, então um dashboard lento nunca sai como saudável. A
reescrita com IA propõe uma tabela gold e um novo dataset, e valida com `EXPLAIN` antes de qualquer coisa ser
apresentada como correção. Ele é só de leitura: não cria nem altera nada no workspace.

Tudo roda em dados sintéticos: o dashboard de demonstração (um painel fictício de aderência ao plano), as tabelas e
os números são gerados para o exemplo.

> **Português.** Versão principal em inglês: [README.md](README.md). O app abre em inglês; o seletor **EN | PT** no
> topo troca o idioma no mesmo endereço, ou use `?lang=pt`. Os nomes dos dashboards, datasets e tabelas da demo ficam
> em português, porque o caso é de planejamento brasileiro; os comentários do código, o notebook e os scripts de deploy
> também seguem em português. Nomes de tabela, coluna e código são os mesmos nos dois idiomas.

Um minuto de app ([vídeo, MP4](docs/media/01-raio-x-e-nota-en.mp4)): a nota da versão lenta, os achados com as
correções e a reescrita com IA validada com `EXPLAIN`. Os outros três vídeos (em inglês):
[achados e correções](docs/media/02-achados-e-receitas-en.mp4),
[reescrita com IA](docs/media/03-reescrita-com-ia-en.mp4),
[antes e depois, modo offline e relatório](docs/media/04-antes-e-depois-offline-relatorio-en.mp4).

## Resultado

O mesmo dashboard nas duas versões, como analisado pelo app no workspace de demonstração. A versão lenta tem os
antipadrões mais comuns encontrados em campo; a otimizada lê tabelas gold.

| Medida | Versão lenta | Versão otimizada |
|---|---|---|
| Nota, de 0 a 100 | **31** (Crítico) | **91** (Saudável) |
| Lógica do dashboard · tabelas · consultas reais | 18 · 33 · 50 | 100 · 100 · 69 |
| Tempo de resposta p95 (30 dias) | 11,3 s | 3,4 s |
| Tempo de resposta p50 (30 dias) | 3,4 s | 678 ms |
| Datasets | 7 | 4 |
| Consultas de widgets, com todas as páginas abertas | 52 | 27 |
| Achados | 21 | 2 |

## Arquitetura

![Arquitetura: a analista, o Databricks App com a coleta, o motor de regras e a reescrita com IA, o SQL warehouse, a Foundation Model API, o Volume do histórico, e os dashboards, o Unity Catalog e o histórico de consultas que ele lê](docs/img/arquitetura.svg)

- A analista escolhe um dashboard da lista, cola a URL ou envia o `.lvdash.json` (modo offline). A definição do
  dashboard é exportada e as consultas de metadados rodam com o token da pessoa, então cada pessoa só analisa o que
  já pode ver.
- A coleta roda em paralelo no SQL warehouse: `information_schema`, `DESCRIBE DETAIL` e `HISTORY`, e
  `system.query.history`.
- O motor de regras (`src/app/xray`) produz os achados, as receitas de correção e a nota. Ele não depende do FastAPI,
  então também pode rodar num notebook ou numa checagem de CI.
- A reescrita com IA envia só metadados para a Foundation Model API, valida a proposta com `EXPLAIN` (embutindo a
  tabela gold como CTE) e devolve qualquer erro ao modelo para correção. O histórico de cada análise é salvo como JSON
  num Volume, para comparar o antes e o depois.

## O app

**Início.** Cole a URL de um dashboard ou escolha um da lista. Cada análise feita fica em "Minhas análises".

![Tela inicial: analisar um dashboard do workspace, modo offline e o histórico](docs/img/01-inicio-en.png)

**Versão lenta.** A nota, as três notas parciais, o p95 real e os datasets em ordem do tempo que realmente gastam.

![Análise da versão lenta: nota 31, Crítico, p95 de 11,3 s](docs/img/02-analise-en.png)

**Achados e correções.** Cada achado traz por que importa, como corrigir e um exemplo de código.

![Achado com a correção: transformação pesada no momento da consulta](docs/img/03-achados-receita-en.png)

## Como rodar

Pré-requisitos: Databricks CLI ≥ 0.250 autenticado, um SQL warehouse (serverless recomendado), um endpoint da
Foundation Model API e um Volume para o histórico.

```bash
# 1. Uma vez, no workspace: o Volume do histórico
#    CREATE VOLUME <catalogo>.<schema>.historico;
# 2. Aponte o app para ele: defina XRAY_VOLUME em src/app/app.yaml como /Volumes/<catalogo>/<schema>/historico
# 3. Gere o frontend
cd src && (cd frontend && npm install && npm run build)
# 4. Faça o deploy do bundle, ajuste as permissões do app e inicie
databricks bundle deploy -t dev -p <perfil> --var warehouse_id=<id> --var volume=<catalogo>.<schema>.historico
python install/pos_deploy.py --profile <perfil> --volume <catalogo>.<schema>.historico
databricks bundle run aibi_dash_xray -t dev -p <perfil>
# 5. Opcional: a demo sintética, com os dashboards lento e otimizado
python demo/rodar_sql.py <perfil> <warehouse> demo/dados_sinteticos.sql <catalogo>.<schema>
python demo/criar_dashboards.py <perfil> <warehouse> <catalogo>.<schema> /Workspace/Shared/aibi-dash-xray/demo
# 6. Testes do motor de regras
python -m pytest -q tests/test_motor.py
```

Para ler o histórico de consultas, a pessoa precisa de `SELECT` em `system.query.history`. O texto da consulta
(`statement_text`) só aparece para administradores da conta e membros do grupo `databricks_pii_access`; sem ele, as
métricas continuam disponíveis, mas ligar cada consulta ao seu dataset fica limitado.

## Como foi construído

O app foi feito primeiro em português. A interface em inglês veio por cima: os textos das telas, as regras, as receitas
de correção e o relatório são bilíngues, e a reescrita segue o idioma da tela. Estas são as decisões e armadilhas que
mudaram o resultado:

- **A nota não esconde um dashboard lento.** Ela é limitada pelo p95 real: com p95 de 11,3 s, a versão lenta não passa
  de 69, e os achados a levam para 31.
- **A API de dashboards não aceita o token do usuário** com os escopos disponíveis. A definição é lida como arquivo do
  workspace (`workspace.export` do `.lvdash.json`), que continua aplicando a permissão da pessoa.
- **`system.query.history` cobre a conta inteira.** Filtre por `workspace_id` e conte com atraso de horas na ingestão;
  o app tenta de novo e avisa quando a tabela ainda está sincronizando.
- **Datasets com dimensões e medidas viram views temporárias** (`temp_mv__<id>`), e os widgets consultam a view, não as
  tabelas. O tempo é atribuído a cada dataset ligando a view à consulta que a cria.
- **Medidas de janela em metric views são calculadas depois dos filtros.** Trocar um acumulado feito com `SUM() OVER()`
  pode mudar o número exibido quando o acumulado atual ignora os filtros comuns.
- **O `EXPLAIN` prova que a reescrita compila, não que dá o mesmo resultado.** Por isso a reescrita sai com a lista
  "conferir antes de aplicar", e nada é aplicado.
- **Alguns modelos da Foundation Model API não aceitam `temperature`.** Confira o endpoint antes de definir o parâmetro
  numa chamada nova.

## Ressalvas

- Projeto de exemplo, sem suporte oficial. Revise antes de usar em produção.
- As propostas da IA são validadas só quanto à compilação (`EXPLAIN`). A equivalência do resultado precisa ser conferida
  com a lista de cada proposta.
- As imagens e a demo usam dados sintéticos.
- Os comentários do código, o notebook e os scripts de deploy ainda estão em português; a interface, o README e o
  relatório são bilíngues.
