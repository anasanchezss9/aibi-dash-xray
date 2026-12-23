# Roteiro da demo · AI/BI Dash X-Ray (10 minutos)

**A dor que abre a conversa:** "o painel no Power BI era rápido; no Databricks, cada filtro leva quase um minuto".
Quase sempre o problema não é o volume: é a lógica de pipeline dentro do dashboard (CTEs, joins, conversões de
tipo e window functions refeitas a cada widget) e tabelas sem organização física.

## 1. O dashboard lento (1 min)
Abra **X-Ray Demo · Aderência ao Plano (versão lenta)**. Mostre a página Visão Geral (29 consultas ao abrir) e a
página Filtros (14 filtros). Diga que ele foi montado como em muitos clientes: o SQL veio do BI antigo, as datas
chegam como texto da planilha do plano e o mesmo bloco de lógica foi copiado em vários datasets.

## 2. O raio-x (2 min)
No app, escolha o dashboard na lista e clique em **Raio-X**. Mostre as etapas ao vivo e reforce:
roda **com a identidade de quem usa**, só lê metadados e não altera nada.
- Nota **Crítico** (em torno de 30), com as subnotas de lógica, tabelas e consultas reais (p95 acima de 10 s).
- **Raio-X:** o dataset "Aderência por Linha" tem 11 CTEs e é refeito por 24 widgets.
- **Consultas por página:** por que a Visão Geral pesa.

## 3. Achados e receitas (3 min)
Abra a aba **Achados e receitas** e percorra três:
- **D03 · Transformação pesada:** o porquê e o exemplo de tabela gold.
- **D09 · Conversão de tipo:** `DATE(dt_fechamento) BETWEEN ...` impede o data skipping. Mostre o "antes e depois".
- **T02 · Arquivos pequenos:** 1.500 arquivos de 30 KB na tabela de produção.
Mostre também a aba **Tabelas**, com datas e números guardados como texto.

## 4. Reescrita com IA (3 min)
Clique em **Reescrever com IA** no dataset "Aderência por Linha". Enquanto roda (cerca de 1 minuto), explique:
o modelo recebe só metadados e a proposta é validada com **EXPLAIN** no warehouse, embutindo a gold como CTE.
Mostre o DDL da gold com `CLUSTER BY`, o novo SQL (um `SELECT` simples) e a lista "validar antes de aplicar".

## 5. O antes e depois (1 min)
Analise a **versão otimizada** (mesma informação, lendo a gold): lógica e tabelas com nota **100** e consultas
executando em menos de 1 s. A nota geral ainda cai por causa da **fila do warehouse** compartilhado da demo, o que
mostra o X-Ray separando o que é lógica do que é infraestrutura. Abra o **Relatório PDF** para
mostrar o que o time leva para a reunião. Feche com o modo offline: o SA sem acesso ao ambiente recebe o
`.lvdash.json` e já entrega o diagnóstico.

## Perguntas frequentes
- **Precisa de acesso aos dados?** Não. Só metadados; no modo offline, nem acesso ao workspace.
- **Altera alguma coisa?** Não. O único arquivo gravado é o JSON da análise, no Volume do app.
- **E se a pessoa não tiver acesso a `system.query.history`?** A análise segue sem a parte de consultas reais.
