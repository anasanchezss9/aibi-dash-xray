-- AI/BI Dash X-Ray · dados sintéticos da demo (manufatura fictícia, sem nenhum dado real)
-- Reproduz de propósito os antipadrões mais comuns: datas e números como texto, várias "fotos" do plano por dia,
-- tabela de produção com milhares de arquivos pequenos e sem clustering.
-- ${S} = <catalogo>.<schema> da demo

-- 1) Plano de produção importado de planilha: tudo texto, uma "foto" a cada 6 h com o plano dos 7 dias seguintes
CREATE OR REPLACE TABLE ${S}.plano_producao_importado AS
WITH imp AS (
  SELECT explode(sequence(CAST(date_add(current_date(), -97) AS TIMESTAMP), CAST(current_date() AS TIMESTAMP), INTERVAL 6 HOURS)) AS ts
),
alvo AS (SELECT ts, explode(sequence(date_add(to_date(ts), 1), date_add(to_date(ts), 7))) AS dia FROM imp),
lin AS (
  SELECT CAST(f.id AS STRING) AS fabrica, concat('ENV', lpad(CAST(l.id AS STRING), 2, '0')) AS maquina
  FROM range(1, 4) AS f CROSS JOIN range(1, 11) AS l
),
sk AS (SELECT id AS k FROM range(0, 6))
SELECT lin.fabrica, lin.maquina,
  lpad(CAST(100000 + pmod(hash(lin.fabrica, lin.maquina, sk.k), 400) AS STRING), 12, '0') AS sku_cod,
  concat('Produto ', CAST(100000 + pmod(hash(lin.fabrica, lin.maquina, sk.k), 400) AS STRING)) AS sku_descricao,
  date_format(alvo.dia, 'dd/MM/yyyy') AS data,
  date_format(alvo.ts, 'dd/MM/yyyy H:mm') AS data_hora_importacao,
  replace(CAST(round(300 + rand() * 500, 1) AS STRING), '.', ',') AS volume_1_t,
  replace(CAST(round(300 + rand() * 500, 1) AS STRING), '.', ',') AS volume_2_t,
  replace(CAST(round(200 + rand() * 400, 1) AS STRING), '.', ',') AS volume_3_t,
  concat('plano_', date_format(alvo.ts, 'yyyyMMdd_HHmm'), '.xlsx') AS arquivo_origem
FROM alvo CROSS JOIN lin CROSS JOIN sk;

-- 2) Produção realizada (apontamentos do ERP): 6 milhões de linhas em ~1.500 arquivos pequenos, sem clustering
CREATE OR REPLACE TABLE ${S}.producao_realizada_erp AS
WITH g AS (
  SELECT id, CAST(pmod(hash(id, 'd'), 96) AS INT) AS d, CAST(pmod(hash(id, 'f'), 3) AS INT) AS f,
    CAST(pmod(hash(id, 'l'), 10) AS INT) AS l, CAST(pmod(hash(id, 'k'), 6) AS BIGINT) AS k,
    CAST(pmod(hash(id, 'h'), 24) AS INT) AS h, CAST(pmod(hash(id, 't'), 4) AS INT) AS t
  FROM range(0, 6000000)
)
SELECT /*+ REPARTITION(1500) */
  date_add(current_date(), -d) AS dt_lancamento_doc,
  concat(lpad(CAST(h AS STRING), 2, '0'), ':', lpad(CAST(pmod(id, 60) AS STRING), 2, '0'), ':00') AS hr_lancamento,
  element_at(array('FABRICA NORTE', 'FABRICA SUL', 'FABRICA LESTE'), f + 1) AS fabrica,
  concat('ENV', lpad(CAST(l + 1 AS STRING), 2, '0')) AS linha_envase,
  100000 + pmod(hash(CAST(f + 1 AS STRING), concat('ENV', lpad(CAST(l + 1 AS STRING), 2, '0')), k), 400) AS cd_material,
  concat(CAST(pmod(h, 3) + 1 AS STRING), ' Turno') AS dc_turno,
  -- cada linha tem uma eficiência própria (80% a 116%), para o painel ter linhas acima e abaixo do plano
  round((2.4 + rand() * 6) * (0.80 + pmod(l * 37 + f * 11, 10) / 25.0), 2) AS qt_final,
  element_at(array('ZENV', 'ZPAC', 'ZFAB', 'ZENV'), t + 1) AS cd_tipo_material
FROM g;

-- 3) Paradas (OEE): tempo em texto com vírgula
CREATE OR REPLACE TABLE ${S}.paradas_oee AS
SELECT
  CAST(date_add(current_date(), -CAST(pmod(id, 96) AS INT)) AS TIMESTAMP) + make_interval(0, 0, 0, 0, CAST(pmod(id * 5, 24) AS INT), CAST(pmod(id, 60) AS INT), 0) AS dt_fechamento,
  concat(element_at(array('NORTE', 'SUL', 'LESTE'), CAST(pmod(id, 3) AS INT) + 1), '-ENVASE') AS vc_work_center,
  concat('ENV', lpad(CAST(pmod(id, 10) + 1 AS STRING), 2, '0')) AS vc_linha,
  CASE WHEN pmod(id, 5) = 0 THEN 'Planned' ELSE 'Unplanned' END AS vc_tipo_parada,
  element_at(array('Quebra de equipamento', 'Falta de insumo', 'Setup', 'Qualidade', 'Falta de MO', 'Limpeza'), CAST(pmod(id * 3, 6) AS INT) + 1) AS vc_motivo1,
  replace(CAST(round(5 + rand() * 90, 1) AS STRING), '.', ',') AS dec_tempo
FROM range(0, 1500000);

-- 4) Base agregada de reclamações × faturamento (para o PPM)
CREATE OR REPLACE TABLE ${S}.reclamacoes_faturamento_agg AS
SELECT
  year(add_months(date_trunc('MONTH', current_date()), -CAST(pmod(id, 24) AS INT))) AS periodo,
  CAST(add_months(date_trunc('MONTH', current_date()), -CAST(pmod(id, 24) AS INT)) AS DATE) AS data_mes,
  element_at(array('Marca A', 'Marca B'), CAST(pmod(id, 2) AS INT) + 1) AS empresa,
  element_at(array('BRASIL', 'HISPANICA'), CAST(pmod(id * 7, 2) AS INT) + 1) AS regiao,
  element_at(array('Perfumaria', 'Corpo', 'Rosto', 'Cabelos', 'Maquiagem'), CAST(pmod(id * 3, 5) AS INT) + 1) AS categoria,
  concat('Linha ', CAST(pmod(id, 40) AS STRING)) AS marca,
  CASE WHEN pmod(id, 4) = 0 THEN 'SIM' ELSE 'NAO' END AS desvio_manufatura,
  CAST(rand() * 3 AS BIGINT) AS qtd_reclamada,
  CAST(5000 + rand() * 20000 AS BIGINT) AS qtd_faturada
FROM range(0, 400000);

-- 5) GOLD da versão otimizada: a mesma regra de negócio, calculada uma vez por carga, com tipos certos e CLUSTER BY
CREATE OR REPLACE TABLE ${S}.fato_plano_real_linha_dia
CLUSTER BY (data_producao, fabrica)
AS
WITH plano_raw AS (
  SELECT element_at(array('NORTE', 'SUL', 'LESTE'), CAST(fabrica AS INT)) AS fabrica, maquina AS linha,
    NULLIF(regexp_replace(sku_cod, '^0+', ''), '') AS sku,
    to_date(data, 'dd/MM/yyyy') AS data_producao,
    to_timestamp(data_hora_importacao, 'dd/MM/yyyy H:mm') AS ts,
    CAST(replace(volume_1_t, ',', '.') AS DOUBLE) + CAST(replace(volume_2_t, ',', '.') AS DOUBLE)
      + CAST(replace(volume_3_t, ',', '.') AS DOUBLE) AS programado
  FROM ${S}.plano_producao_importado
),
foto AS (
  SELECT fabrica, data_producao, max(ts) AS ts FROM plano_raw
  WHERE ts < CAST(data_producao AS TIMESTAMP) GROUP BY fabrica, data_producao
),
plano AS (
  SELECT p.fabrica, p.data_producao, p.linha, p.sku, sum(p.programado) AS programado
  FROM plano_raw p JOIN foto f ON p.fabrica = f.fabrica AND p.data_producao = f.data_producao AND p.ts = f.ts
  GROUP BY ALL
),
realz AS (
  SELECT replace(fabrica, 'FABRICA ', '') AS fabrica,
    CASE WHEN CAST(substr(hr_lancamento, 1, 2) AS INT) < 6 THEN date_add(dt_lancamento_doc, -1) ELSE dt_lancamento_doc END AS data_producao,
    linha_envase AS linha, CAST(cd_material AS STRING) AS sku, sum(qt_final) AS realizado
  FROM ${S}.producao_realizada_erp WHERE cd_tipo_material IN ('ZENV', 'ZPAC') GROUP BY ALL
),
base AS (
  SELECT coalesce(p.fabrica, r.fabrica) AS fabrica, coalesce(p.data_producao, r.data_producao) AS data_producao,
    coalesce(p.linha, r.linha) AS linha, coalesce(p.sku, r.sku) AS sku,
    coalesce(p.programado, 0) AS programado, coalesce(r.realizado, 0) AS realizado
  FROM plano p FULL OUTER JOIN realz r
    ON p.fabrica = r.fabrica AND p.data_producao = r.data_producao AND p.linha = r.linha AND p.sku = r.sku
)
SELECT *, concat(fabrica, '|', linha) AS chave_linha,
  sum(programado) OVER (PARTITION BY fabrica, data_producao, linha) > 0
    AND sum(realizado) OVER (PARTITION BY fabrica, data_producao, linha) < 0.9 * sum(programado) OVER (PARTITION BY fabrica, data_producao, linha)
    AS linha_abaixo_plano_dia,
  current_timestamp() AS dt_carga
FROM base WHERE data_producao <= current_date();

CREATE OR REPLACE TABLE ${S}.paradas_oee_gold
CLUSTER BY (data_producao, fabrica)
AS SELECT to_date(dt_fechamento) AS data_producao, replace(vc_work_center, '-ENVASE', '') AS fabrica, vc_linha AS linha,
  vc_tipo_parada AS tipo_parada, vc_motivo1 AS motivo, CAST(replace(dec_tempo, ',', '.') AS DOUBLE) AS minutos
FROM ${S}.paradas_oee;

CREATE OR REPLACE TABLE ${S}.ppm_mensal_gold
CLUSTER BY (data_mes)
AS
WITH m AS (
  SELECT periodo, data_mes, empresa, regiao, categoria, sum(qtd_reclamada) AS reclamacoes, sum(qtd_faturada) AS faturamento
  FROM ${S}.reclamacoes_faturamento_agg GROUP BY ALL
)
SELECT *, sum(reclamacoes) OVER (PARTITION BY periodo, empresa, regiao, categoria ORDER BY data_mes) AS reclamacoes_acum,
  sum(faturamento) OVER (PARTITION BY periodo, empresa, regiao, categoria ORDER BY data_mes) AS faturamento_acum
FROM m;

CREATE OR REPLACE TABLE ${S}.dim_filtros_ppm AS
SELECT DISTINCT empresa, regiao, categoria FROM ${S}.reclamacoes_faturamento_agg;
