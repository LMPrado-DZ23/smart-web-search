# EXECUTION_STATE — Searchlight V6.0

Ledger operacional do programa **V6.0** (marco intermediário V5.0). Fonte de verdade de
estado: repositório, testes, saída de comandos e artefatos de workflow. Este documento
registra o que foi executado, com que resultado e com qual evidência — não substitui a
verificação.

## 1. Identidade e ambiente

| Campo | Valor |
|---|---|
| Repositório | `https://github.com/LMPrado-DZ23/smart-web-search` |
| Checkout | `C:\Users\lmpra\Documents\Codex\2026-12-03\https-github-com-lmprado-dz23-smart\work\github-sync` |
| Branch de trabalho | `feat/searchlight-next` (criada a partir de `master`) |
| `master` | `21d4e75dffc79813b1a70d10a7dbe66137860be5` — intacta |
| Release alvo | V6.0 (F0–F15); primeiro marco V5.0 |
| Plataforma | Windows 11, PowerShell, `chcp 65001` |
| Python local | 3.12.10 (`sys.flags.utf8_mode=0`, `locale=cp1252` sem `PYTHONUTF8`) |
| Python CI | 3.11.18 (Ubuntu, GitHub Actions) |
| Runner de teste | `PYTHONPATH=src python -m pytest -q` |
| Data do registro | 2026-12-04 (UTC-3) |

## 2. Verificação de estado (§2 do goal) — resultado literal

```
$ git status --short
?? work/
$ git branch --show-current
master
$ git log -5 --oneline --decorate
21d4e75 (HEAD -> master, origin/master, origin/HEAD) feat: retry Firecrawl rate limits
eed3387 docs: publish Brave and Kagi adapter evidence
f58f5f7 fix: preserve Brave web results on context fallback errors
00bebec chore: expose redacted HTTP diagnostics
21a2f3f fix: keep Brave context client alive
$ git remote -v
origin  https://github.com/LMPrado-DZ23/smart-web-search.git (fetch)
origin  https://github.com/LMPrado-DZ23/smart-web-search.git (push)
```

- `work/` é diretório não rastreado com artefatos baixados por execuções anteriores
  (`external-full-47230192890/`, `external-run-47228771610/`). Nenhum arquivo rastreado
  foi modificado; nada foi sobrescrito nem descartado.
- `git fetch --all` não pôde gravar `.git/FETCH_HEAD` sob o sandbox de escrita do host
  (`Permission denied`). O remoto já estava em `origin/master == HEAD` na leitura
  anterior; a sincronização remota foi refeita via consultas somente-leitura do `gh`.
- A cópia `...\searchlight` **não é** um repositório Git (sem `.git`); é cópia de trabalho.
  O checkout Git canônico é `work\github-sync`.
- Não existe `AGENTS.md` no checkout nem em ancestrais; aplicam-se `~/.dsh/AGENTS.md` e o
  goal do programa.

## 3. Workflow `47235859069` — status conhecido (P0-1)

```
$ gh run view 47235859069 --json status,conclusion,jobs
status: completed | conclusion: success
job verify-and-benchmark        -> success (00:23:37 → 00:24:15Z)
job external-authorized-matrix  -> success (00:23:38 → 00:39:35Z)
```

- Commit: `21d4e75dffc79813b1a70d10a7dbe66137860be5`.
- Artefatos publicados: `searchlight-benchmark-21d4e75…` (1.463 B) e
  `searchlight-external-benchmark-21d4e75…` (10.296 B comprimidos).
- Nenhum segredo foi impresso: os relatórios são gerados pelo harness com
  `credential_policy: environment only; values are never serialized`. Varredura por
  `api[_-]?key|secret|bearer|authorization|sk-|token=` no relatório externo retorna
  apenas o literal `API_KEY` dentro de mensagens `set <VAR>_API_KEY` de provedores
  `not_configured`. Nenhum valor de credencial está presente.

## 4. Ledger de requisitos

Status permitidos: `NOT_STARTED`, `IN_PROGRESS`, `PASS`, `FAIL`, `NOT_CONFIGURED`,
`BLOCKED_BY_ENVIRONMENT`, `BLOCKED_BY_EXTERNAL_DEPENDENCY`, `DEFERRED_TO_RELEASE`.

| ID | Item | Release / Fase | Dono | Dependência | Status | Teste / verificação | Artefato | SHA | Próximo passo |
|---|---|---|---|---|---|---|---|---|---|
| P0-1 | Workflow `47235859069` em estado desconhecido | V6.0 / F0 | dsh | — | **PASS** | `gh run view 47235859069 --json status,conclusion,jobs` → `completed/success`, 2 jobs `success` | relatório externo e baseline CI baixados | `21d4e75` | encerrado |
| P0-2 | Encoding UTF-8 em `tests/test_sites_library.py` | V6.0 / F0 | dsh | — | **PASS** | sem `PYTHONUTF8`: 2 failed/149 passed antes; 151 passed depois; com `PYTHONUTF8=1`: 151 passed | `tests/test_sites_library.py:62,88` | `b6828d2` | encerrado |
| P1-1 | Brave `context_fallback_HTTP_400` com zero resultados | V6.0 / F5 | dsh | contrato Brave | **BLOCKED_BY_EXTERNAL_DEPENDENCY** | 30/30 HTTP `ok`, `result_count=0`, `error=context_fallback_HTTP_400` em todas as linhas | `benchmark-report-external-11-targets-2026-12-04.json` | `21d4e75` | diagnosticar 400 do endpoint LLM Context com código sanitizado; não declarar Brave funcional |
| P1-2 | SearXNG sem instância autorizada `?format=json` | V6.0 / F5 | dsh | instância autorizada | **BLOCKED_BY_EXTERNAL_DEPENDENCY** | 30/30 `status=error` (JSON não reconhecido) | idem | `21d4e75` | obter instância autorizada que responda JSON; até lá `NOT_CONFIGURED` |
| P1-3 | Open-WebSearch, Agent Search, Jiro sem contrato | V6.0 / F5 | dsh | contrato oficial | **NOT_CONFIGURED** | 30/30 `not_configured` cada, com `set <VAR>_API_KEY` | idem | `21d4e75` | identificar produto/contrato oficial; sem contrato permanece `NOT_CONFIGURED` |
| P1-4 | `winner_claimable` falso | V6.0 / F2 | dsh | cobertura + plano + custo | **IN_PROGRESS** | `winner_claimable=false` no relatório V6: 150/150 `ok`, mas um provedor, 1 repetição e sem plano/custo; motivo literal: “requires full dataset, at least two complete providers, three or more repeats, explicit plans and per-query costs” | `benchmark-report-v6-searchlight.json` | `edc37e5` | manter gate fechado; só abrir com ≥2 provedores, ≥3 repetições, plano e custo reais |
| F0-A | Baseline reproduzível congelado | V6.0 / F0 | dsh | P0-1 | **PASS** | baseline CI sem credencial 10/10 `ok`; matriz externa 330 linhas | `benchmark-baseline-v6.json`, `benchmark-report-external-11-targets-2026-12-04.json` | `21d4e75` | encerrado |
| F0-B | Lint e suíte verdes | V6.0 / F0 | dsh | P0-2 | **PASS** | `ruff check src tests benchmarks` → `All checks passed`; `pytest -q` → 151 passed (com e sem `PYTHONUTF8`) | saída de terminal nesta rodada | working tree | repetir em cada fase |
| F0-C | Ledger criado e atualizado | V6.0 / F0 | dsh | — | **PASS** | este arquivo | `docs/EXECUTION_STATE.md` | working tree | atualizar antes/depois de cada fase |
| F2-A | Dataset congelado de 150 queries | V6.0 / F2 | dsh | — | **PASS** | `verify_lock` valida sha256 e quotas; 150 total, 90 tuning / 60 holdout | `benchmarks/datasets/v6/queries.json` + `dataset.lock.json` | `40f40cb` | encerrado |
| F2-B | Rubrica, split e denominador fixo | V6.0 / F2 | dsh | F2-A | **PASS** | `docs/benchmark-rubric.md`; P@K com denominador K fixo; kappa ≥ 0,70 para validar relevância | `docs/benchmark-rubric.md` | `edc37e5` | anotação dupla pendente (gate de ranking bloqueado) |
| F3-A | Pipeline comum e dedup canônico | V6.0 / F3 | dsh | F2 | **PASS** | `processing/pipeline.py` usado por `web_search`, `web_search_structured` e `web_search_and_read`; dedup canônico com testes | `src/searchlight/processing/pipeline.py` | `9cebc41` | encerrado |
| F3-B | Ablação no dataset V6 | V6.0 / F3 | dsh | F3-A | **PASS** | 4 variantes × 16 queries holdout `doc_lookup`, mesmo pool de candidatos | `benchmark-ablation-v6.json` | `679e559` | correção do ranking e re-medição no tuning (F3b) |
| F3-C | Correção do ranking + chunks + resposta extrativa | V6.0 / F3 | codex | F3-B | IN_PROGRESS | `pytest tests/test_answer.py tests/test_evidence.py` → 13 passed; suíte → 211 passed; `ruff` → All checks passed; ablação tuning ainda mostra perda no filtro | `src/searchlight/processing/evidence.py`, `src/searchlight/server.py`, `tests/test_answer.py`, `tests/test_evidence.py` | working tree | reduzir a perda do filtro no tuning e repetir holdout; só então avaliar a meta P@5 |

## 5. Baseline F0 congelado

Fonte: run `47235859069`, commit `21d4e75`, dataset SHA-256
`bc37b7e5c854ef6eb59eccd5126bc033c67aa3122474db65cea18d2de70403bd`, 10 queries,
K=5, 3 repetições, região `global`, atraso 1,0 s entre requisições.

Matriz externa (330 linhas; 209 chamadas `ok`):

| Alvo | Status | P@5 | R@5 | NDCG@5 | Cobertura | Latência média | Extração | Citações | Custo completo | Plano |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| brave | ok 30/30 | 0,000 | 0,000 | 0,000 | 0,000 | 165,8 ms | 0,0 | 0,0 | não | — |
| tavily | ok 30/30 | 0,320 | 0,700 | 0,451 | 0,700 | 807,9 ms | 5,0 | 5,0 | sim (0,0) | `0` (placeholder) |
| exa | ok 30/30 | 0,760 | 1,000 | 1,000 | 1,000 | 544,8 ms | 5,0 | 5,0 | sim (0,0) | `0` (placeholder) |
| firecrawl | ok 29/30, rate_limited 1 | 0,600 | 0,897 | 0,897 | 0,897 | 3344,7 ms | 4,79 | 5,0 | não | — |
| searxng | error 30/30 | — | — | — | — | — | — | — | não | — |
| open-websearch | not_configured 30/30 | — | — | — | — | — | — | — | não | — |
| agent-search | not_configured 30/30 | — | — | — | — | — | — | — | não | — |
| kagi | ok 30/30 | 0,867 | 1,000 | 0,901 | 1,000 | 1255,1 ms | 5,0 | 5,0 | não | — |
| perplexity | ok 30/30 | 0,920 | 1,000 | 1,000 | 1,000 | 2544,8 ms | 1,0 | 5,0 | sim (0,0) | `0` (placeholder) |
| serper | ok 30/30 | 0,640 | 0,800 | 0,800 | 0,800 | 930,9 ms | 5,0 | 5,0 | não | — |
| jiro | not_configured 30/30 | — | — | — | — | — | — | — | não | — |

Baseline Searchlight sem credencial (mesmo run, job `verify-and-benchmark`, 10 queries,
K=5, 1 repetição): 10/10 `ok`, disponibilidade 1,0, P@5 0,20, R@5 0,50, NDCG@5 0,50,
cobertura 0,50, latência média 1914,4 ms, extração 5,0, citações 5,0.

Leitura honesta: a matriz está **incompleta** (1 provedor rate-limited, 1 com erro de
contrato, 3 sem configuração, 1 normalizando zero resultados). Métricas de relevância
são julgadas por domínio pelo curador do dataset, não são relevância exaustiva da web.
Nenhuma superioridade global é alegada e `winner_claimable` permanece **falso**.

**Reprodutibilidade:** o mesmo comando sem credencial foi reexecutado localmente
(Python 3.12.10, Windows, `--repeats 1`): 9/10 `ok`, disponibilidade 0,9, P@5 0,1333,
R@5 0,4444, NDCG@5 0,3763, cobertura 0,4444, latência média 3532,7 ms. A query `q05`
(zh) falhou com erro genérico `SearchError` em 3187 ms. Conclusão: o **harness** é
reproduzível (mesmo dataset/hash, mesmo formato, mesmo gate), mas a disponibilidade
live **varia** entre execuções (10/10 no CI, 9/10 local). Por isso as métricas ficam
presas a um run datado e nenhuma alegação permanente é feita.

EVIDENCE: `SEARCHLIGHT_BENCHMARK_PROVIDERS=searchlight python benchmarks/benchmark_compare.py --max-results 5 --repeats 1` -> 9/10 ok, q05 `SearchError` (saída local, `%TEMP%\sl-local-f0-repro.json`)

## 6. Achados de auditoria (S1–S9; S1–S3 e S6–S9 corrigidos; S4/S5 abertos em F6/F4)

| ID | Achado | Evidência | Severidade | Fase |
|---|---|---|---|---|
| S1 | **Corrigido em `b2deb30`**: TLS degradava para `verify=False` sem opt-in e sem marcar o resultado; agora exige `SEARCHLIGHT_ALLOW_INSECURE_TLS=true` e devolve `tls_verified=false` quando o operador opta | `tests/test_reader.py` (2 testes de SSL); smoke `https://example.com` → 200, `tls_verified=True` | P1 | F1 |
| S2 | **Corrigido em `70ca558`**: validação só olhava o literal da URL; agora `_validate_target` resolve A/AAAA via `resolve_host_addresses` e recusa qualquer endereço privado/loopback/link-local/reserved/multicast (inclusive IPv4 mapeado em IPv6) | `tests/test_reader.py::TestSsrfAndRedirects` (5 testes herméticos, sem rede) | P1 | F1 |
| S3 | **Corrigido em `70ca558`**: `follow_redirects=True` seguia qualquer destino; agora `fetch_page` segue redirects manualmente (301/302/303/307/308), revalida cada hop com DNS e limita a 5 saltos | `tests/test_reader.py::TestSsrfAndRedirects`; live `https://httpbingo.org/redirect/2` → 200 em `/get` | P1 | F1 |
| S4 | Módulo de acesso (Anexo H) inexistente: `src/searchlight/access/` ausente | `Test-Path src\searchlight\access` → `False` | P0 para V5.0 | F6 |
| S5 | Falha de busca chega como `SearchError` genérico, sem classe diagnóstica (timeout/upstream/parse) | run local F0, `q05` (zh), 3187 ms | P2 | F4 |
| S6 | **Corrigido em `daff51a`**: a conexão usava o hostname, deixando janela de DNS rebinding. Agora `_pinned_request` conecta ao IP validado mantendo `Host` e `sni_hostname` do hostname, então certificado e virtual-host continuam verificados; `resolved_ip` fica registrado no `FetchedPage` | live `fetch_page("https://example.com")` → 200, `resolved_ip=2606:4700:10::ac42:93f3`, `tls_verified=True`; testes `TestSsrfAndRedirects` | P1 | F1 |
| S7 | **Corrigido em `950dcc1`**: a chave de cache de `web_read` omitia `mode` (uma leitura `full` era devolvida a um pedido `preview`) e usava a URL crua | `src/searchlight/server.py` (`normalize_cache_url(...)`, `mode=mode`); `tests/test_cache.py::TestCacheUrlNormalization` (6 testes) | P1 | F1 |
| S8 | **Corrigido em `66d94bb`**: o boost de fonte casava por substring, então `evil-anthropic.com` recebia o boost de `anthropic.com` | `sites_library._domain_matches` (host exato ou subdomínio real, sem substring); teste de domínio sósia | P1 | F1 |
| S9 | **Corrigido em `66d94bb`**: domínio auto-aprendido por qualidade de extração era gravado com `boost=true`, confundindo qualidade de extração com credibilidade | `_auto_add_domain` grava `boost=false`; teste dedicado | P1 | F1 |
| S10 | **Mitigado em `64900c9`**: o pipeline piorava `doc_lookup` porque o rerank por sobreposição promovia páginas que repetem a query. Consultas de documentação agora usam `DOC_OPTIONS` (sem rerank, cap 10). Tuning: full 0,2417 → intent 0,4167 (P@5) e MRR 0,5386 → 0,8139; holdout: 0,2250 → 0,3250 e 0,5611 → 0,6632. Residual vem do `filter` | `benchmark-ablation-tuning-doc_lookup.json`, `benchmark-ablation-v6.json` | P1 (qualidade) | F3 |
| S11 | **Mitigado em `64900c9`**: cap de 2 por domínio removia documentos oficiais; `deduplicate(max_per_domain=...)` e `DOC_OPTIONS.max_per_domain=10` | `tests/test_pipeline.py`; ablação acima | P2 (qualidade) | F3 |
| S12 | **Corrigido em `64900c9`**: a métrica de ablação contava a mesma página duas vezes como dois acertos, inflando o `raw`; agora as URLs são canonicalizadas antes do score | `benchmarks/ablation.py::_unique_canonical`; teste dedicado | P2 (método) | F3 |

Estes achados foram lidos no código nesta rodada, não inferidos de relatório antigo.

## 7. Gates por fase

| Fase | Escopo | Status | Base da decisão |
|---|---|---|---|
| F0 | Baseline e estabilização | **PASS** | workflow conhecido; P0-2 corrigido; lint/suíte verdes; baseline congelado; ledger criado |
| F1 | Segurança (TLS, SSRF, cache, segredos) | **PASS** | S1–S3 e S6–S9 corrigidos e testados (`b2deb30`, `70ca558`, `daff51a`, `950dcc1`, `66d94bb`, `0714efb`); 175 passed; `verify=False` só no caminho opt-in; secret scan sem segredo real; corpus em `docs/adversarial-corpus.md` |
| F2 | Benchmark 150 queries + rubrica + `dataset.lock.json` | **PASS** | dataset de 150 queries com lock verificado (sha256 `932d6374…`), split 90/60, rubrica 0–3 congelada; harness carrega o dataset travado e falha fechado em drift; relatório cru com 150/150 `ok`; relevância permanece provisória (kappa pendente) e bloqueia o gate de ranking |
| F3 | Retrieval (pipeline comum, dedup, RRF/BM25, rerank, extrativo) | **IN_PROGRESS** | pipeline comum + dedup canônico; resposta extrativa/chunks self-verified; direcionamento oficial `site:` testado em smoke (`3→7`, `0→6`, `2→6`); **meta P@5 ≥ 0,70 não atingida** (holdout 0,3250 com relevância provisória) |
| F4 | Resiliência (timeout, breaker, cache, falhas tipadas) | IN_PROGRESS | circuit breaker/pacer herdados; deadline global, cancelamento, concorrência limitada e falhas tipadas implementados/testados; janela longa e métricas operacionais ainda pendentes |
| F5 | FREE_ONLY (motores e verticais) | **IN_PROGRESS** | P1-1/P1-2 bloqueados; P1-3 `NOT_CONFIGURED` |
| F6 | ACESSO (F6-CORE obrigatório) | IN_PROGRESS | detector tipado, corpus, métricas, orçamento e cancelamento local self-verified; falta p95 ponta a ponta em CI e probe autorizado real |
| F7 | Distribuição (wheel/sdist, Docker, instalação limpa, SBOM) | IN_PROGRESS | wheel/sdist, CLI 4.1.0, Docker não-root e SBOM CycloneDX 1.5 aprovados localmente; execução CI remota ainda pendente |
| F8–F9 | REST/OpenAPI, SDK, Studio | DEFERRED_TO_RELEASE | V5.1 |
| F10–F12 | Reader universal, research/evidence, multimodal | DEFERRED_TO_RELEASE | V5.2 |
| F13 | Escala, isolamento, observabilidade | DEFERRED_TO_RELEASE | V5.3 |
| F14–F15 | Benchmark ampliado, auditoria independente, RC | DEFERRED_TO_RELEASE | V6.0 |

## 8. Matriz MUST / SHOULD / COULD / WONT (V5.0)

| Classe | Itens |
|---|---|
| MUST | núcleo MCP/CLI; segurança; busca keyless; ranking; motor de acesso F6-CORE; benchmark; distribuição |
| SHOULD | fontes verticais adicionais; resposta extrativa; F6-EXT quando configurado |
| COULD | provedores comerciais adicionais sob autorização |
| WONT (V5.0) | Studio, OCR, alta disponibilidade, multi-tenant, SDK/REST completo |

Nenhum item MUST foi rebaixado nesta rodada.

## 9. Evidências

- `EVIDENCE: gh run view 47235859069 --json status,conclusion,jobs -> completed/success, 2 jobs success (docs/EXECUTION_STATE.md:56)`
- `EVIDENCE: python -m pytest -q sem PYTHONUTF8 -> 2 failed, 149 passed; após correção -> 151 passed (tests/test_sites_library.py:62)`
- `EVIDENCE: python -m pytest -q com PYTHONUTF8=1 -> 151 passed (tests/test_sites_library.py:88)`
- `EVIDENCE: python -m ruff check src tests benchmarks -> All checks passed (working tree)`
- `EVIDENCE: gh api .../artifacts -> 2 artefatos não expirados, 10.296 B e 1.463 B (docs/EXECUTION_STATE.md:63)`
- `EVIDENCE: varredura api_key|secret|bearer|authorization|sk-|token= -> único literal API_KEY (benchmark-report-external-11-targets-2026-12-04.json)`
- `EVIDENCE: winner_claimable -> false; configured_success_count -> 209/330 (benchmark-baseline-v6.json:49)`
- `EVIDENCE: ruff/pytest pós-correção -> 151 passed (docs/EXECUTION_STATE.md:120)`
- `EVIDENCE: commit b2deb30 -> fix(reader): require explicit opt-in for unverified TLS; 152 passed; ruff All checks passed (tests/test_reader.py:172)`
- `EVIDENCE: fetch_page("https://example.com") -> HTTP 200, tls_verified=True (src/searchlight/reader/fetcher.py:118)`
- `EVIDENCE: commit 70ca558 -> fix(reader): resolve DNS and revalidate every redirect; 158 passed; ruff All checks passed (tests/test_reader.py::TestSsrfAndRedirects)`
- `EVIDENCE: fetch_page("https://httpbingo.org/redirect/2") -> 200 em https://httpbingo.org/get, tls_verified=True (src/searchlight/reader/fetcher.py)`
- `EVIDENCE: commit daff51a -> fix(reader): pin fetches to the validated IP address; 161 passed; live example.com -> 200, resolved_ip IPv6, tls_verified=True (tests/test_reader.py)`
- `EVIDENCE: commit 950dcc1 -> fix(cache): separate read modes and normalize cache URLs; 167 passed; ruff All checks passed (tests/test_cache.py)`
- `EVIDENCE: git grep verify=False -> apenas src/searchlight/reader/fetcher.py:234, dentro do caminho opt-in (src)`
- `EVIDENCE: secret scan (git grep) -> 0 segredos reais; 3 placeholders ghp_/AKIA em tests/test_processing.py:105,111,128`
- `EVIDENCE: commits 66d94bb, 0714efb -> 175 passed; ruff All checks passed; corpus em docs/adversarial-corpus.md`
- `EVIDENCE: pytest tests/test_dataset.py -> 12 passed; suíte completa -> 187 passed com exit 0 usando --basetemp (tests/test_dataset.py)`
- `EVIDENCE: lock sha256 -> 932d63741377140bb470fc2ae11752494a35b893940a17b311f7104dd849906e; run metadata dataset_sha256 prefixo 932d63741377 (benchmark-report-v6-searchlight.json)`
- `EVIDENCE: SEARCHLIGHT_BENCHMARK_PROVIDERS=searchlight ... --queries benchmarks/datasets/v6/queries.json -> 150/150 ok, availability 1.0, P@5 0.1907, R@5 0.5267, NDCG 0.4577, latência média 4246.1 ms, winner_claimable=false (benchmark-report-v6-searchlight.json)`
- `EVIDENCE: pytest -q --basetemp -> 196 passed; ruff All checks passed (tests/test_pipeline.py, tests/test_ablation.py)`
- `EVIDENCE: python benchmarks/ablation.py --category doc_lookup --split holdout -> raw P@5 0.3625 / MRR 0.7292; dedup 0.2750 / 0.7292; full 0.2125 / 0.4278; 16 queries (benchmark-ablation-v6.json)`
- `EVIDENCE: pytest -q --basetemp -> 198 passed; ruff All checks passed (commit 64900c9)`
- `EVIDENCE: ablation tuning doc_lookup -> raw 0.4583/0.9097; full 0.2417/0.5386; intent 0.4167/0.8139 (benchmark-ablation-tuning-doc_lookup.json)`
- `EVIDENCE: ablation holdout doc_lookup (pós-correção, URLs canônicas) -> raw 0.3500/0.7500; full 0.2250/0.5611; intent 0.3250/0.6632 (benchmark-ablation-v6.json)`

## 10. Riscos e bloqueios

1. **Cobertura incompleta** — SearXNG sem resposta JSON autorizada, três alvos sem contrato,
   Brave sem resultados normalizados, Firecrawl com 1 rate limit. Qualquer alegação
   comparativa global continua inválida.
2. **Metadados de plano e custo** — apenas Tavily, Exa e Perplexity têm custo; o rótulo de
   plano é `0`, rejeitado pelo gate. Custo/plano reais por consulta continuam ausentes.
3. **Segurança** — F1 PASS: S1–S3 e S6–S9 corrigidos. Residuais registrados: cache single-tenant
   (sem tenant/policy por requisição) e conteúdo com instrução oculta não é assertado na
   extração (conteúdo remoto é dado por política, não por teste).
4. **Sandbox do host** — o checkout fica fora do workspace de escrita do DSH; as operações
   de arquivo e Git desta rodada foram executadas pelo terminal autorizado do dispositivo.

## 11. Atualização Google CSE runtime — codex em 2026-12-04

- O `NativeBackend` agora possui `google_cse` como backend opcional e usa somente o endpoint oficial `https://www.googleapis.com/customsearch/v1`.
- O failover automático inclui Google CSE apenas quando `GOOGLE_CSE_API_KEY` e `GOOGLE_CSE_CX` estão configurados; a ausência dessas variáveis não gera erro nem altera os demais backends.
- A seleção explícita está disponível por `SEARCHLIGHT_BACKEND=google_cse` e `search_config(action="set_backend", backend="google_cse")`.
- Testes herméticos cobrem cadeia sem configuração, seleção explícita e payload/normalização da resposta JSON. Não houve chamada externa nem uso de credencial real.
- Suíte completa: `272 passed`, 1 warning opcional; Ruff: `All checks passed`.

EVIDENCE: `$env:PYTHONPATH='src'; pytest -q --basetemp=work/pytest-temp` → `272 passed` (`tests/test_resilience.py`, teste de Google CSE).
EVIDENCE: `python -m ruff check src tests` → `All checks passed` (`src/searchlight/search/native.py`).

O gate não é uma aprovação de cota, cobertura ou relevância do Google: isso exige chave/CX autorizados e execução externa separada.

## 13. Atualização multilíngue — codex em 2026-12-04

- O parâmetro `language` das ferramentas MCP agora chega ao `NativeBackend` e é aplicado por contexto de tarefa aos headers `Accept-Language` dos motores nativos.
- `web_search`, `web_search_structured` e `web_search_and_read` foram alinhadas; tags inválidas ou com tentativa de injeção são ignoradas.
- O isolamento usa `contextvars`, evitando que requisições concorrentes compartilhem o idioma umas das outras.
- Suíte completa → `278 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_search.py` → teste de normalização, rejeição de `pt\r\n...` e restauração do contexto; `src/searchlight/search/native.py` → `_invoke_engine`/`_language_headers`.

## 14. Atualização recência — codex em 2026-12-04

- `time_range` agora chega ao `NativeBackend` e é aplicado por contexto isolado, em vez de somente compor a chave de cache.
- Mapeamentos públicos implementados: Google CSE `dateRestrict`, DuckDuckGo `df` e Brave `time`; Yandex/Bing/Baidu mantêm a consulta sem filtro específico quando não há contrato seguro equivalente.
- Valores aceitos: `day`, `week`, `month`, `year`; entradas inválidas são ignoradas sem quebrar a busca.
- Suíte completa → `279 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_resilience.py` → payload Google CSE `dateRestrict=w1`; `src/searchlight/search/native.py` → `_normalize_time_range` e `_ACTIVE_TIME_RANGE`.

## 15. Atualização superfície estruturada — codex em 2026-12-04

- `web_search_structured` agora aceita `language` e `time_range` e os encaminha ao helper nativo, completando a paridade de contrato com as outras duas ferramentas de busca.
- Teste hermético verifica os dois valores no helper fake; suíte completa → `279 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_research.py::test_structured_search_returns_stable_json` → `language="pt-BR"` e `time_range="week"` observados.

## 16. Atualização paridade de qualidade estruturada — codex em 2026-12-04

- `web_search_structured` agora expande a consulta antes da recuperação e aplica as mesmas categorias da Quality Site Library no pós-processamento.
- O JSON mantém a consulta original para agentes downstream; somente a consulta enviada ao provedor é enriquecida.
- Teste hermético e suíte completa → `279 passed`; Ruff → `All checks passed`.

EVIDENCE: `tests/test_research.py::test_structured_search_returns_stable_json` → backend fake recebeu `Python official`, payload retornou query `Python`.

## 12. Atualização F3c smoke de direcionamento — codex em 2026-12-04

- Smoke externo controlado, sem credencial, comparou a mesma consulta antes/depois do `site:` em três consultas documentais.
- FastAPI: domínio oficial apareceu em `3` resultados na consulta original e `7` na expandida.
- SQLAlchemy: `0` na original e `6` na expandida.
- Dockerfile: `2` na original e `6` na expandida.
- A amostra confirma o efeito operacional do direcionamento, mas não é benchmark global: são apenas 3 consultas, houve falhas isoladas de engines no log e o resultado depende do estado atual dos motores públicos.

EVIDENCE: smoke Python com `NativeBackend.federated_search` e `enhance_query` → `3/7`, `0/6`, `2/6` resultados no domínio oficial por consulta; nenhuma chave foi usada.
   `git fetch --all` não grava `.git/FETCH_HEAD` sob o sandbox; use o terminal do dispositivo
   ou eleve a permissão quando for necessário sincronizar.
5. **Relevância provisória** — o dataset V6 é curadoria de um único autor. Sem dois anotadores
   independentes com kappa ≥ 0,70, o gate de ranking permanece bloqueado e as métricas do
   relatório V6 são diagnósticas, não alegação de qualidade.
6. **Ambiente de teste (host)** — `%TEMP%\pytest-of-lmpra\pytest-current` é um symlink quebrado
   com ACL que nega acesso; os testes passam, mas o pytest falha no cleanup final. Neste host,
   rodar com `--basetemp="$env:TEMP\sl-pytest-base"`. Não afeta o CI Linux.
7. **Regressão de ranking (S10/S11)** — mitigada por intenção (`64900c9`), mas o intent ainda
   fica abaixo do pool bruto (holdout P@5 0,3250 vs 0,3500; MRR 0,6632 vs 0,7500), por causa do
   `filter`. A meta bloqueante P@5 ≥ 0,70 em `doc_lookup` **não foi atingida** e a relevância é
   provisória; não declarar atendimento de meta.

## 11. Orçamento consumido nesta rodada

- Commits funcionais: 23 (2 em F0, 3 em F1a, 3 em F1b, 3 em F1c, 3 em F2, 2 de publicação/CI, 3 em F3a, 2 em F3b + 1 de evidência); limite de 3 por sub-fase respeitado.
- Ciclos de correção: 1 de 3 em F0; 1 em F1a; 0 nas demais.
- Chamadas externas pagas: 0. Nenhuma credencial lida ou impressa.
- Tempo de parede: não medido com relógio confiável nesta sessão; o limite foi aplicado por commits (5 de 12) e por fase (2 de 3 em F0, 3 de 3 em F1).

## 12. Comando exato de retomada

```powershell
cd C:\Users\lmpra\Documents\Codex\2026-12-03\https-github-com-lmprado-dz23-smart\work\github-sync
git switch feat/searchlight-next
chcp 65001
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = "src"
python -m ruff check src tests benchmarks
python -m pytest -q
```

**F3b parcial**: política por intenção medida — tuning `full` 0,2417 → `intent` 0,4167 (P@5) e
MRR 0,5386 → 0,8139; holdout 0,2250 → 0,3250 e 0,5611 → 0,6632. A meta P@5 ≥ 0,70 continua
**não atingida**.

Próxima ação: **F3c** — reduzir a perda residual do `filter` em consultas de documentação,
implementar chunks + resposta extrativa com evidência (`web_answer` só depois de pronto) e
repetir a medição no tuning. O gate de meta permanece bloqueado por relevância provisória e
P@5 0,3250.

## 13. Publicação (autorizada em 2026-12-04)

- Branch `feat/searchlight-next` publicado em `origin` (HEAD `c59aedc`), 16 commits à frente de `master`.
- PR #1 aberto contra `master`: https://github.com/LMPrado-DZ23/smart-web-search/pull/1
- CI do PR: run `47245031057` -> `completed/success` (`verify-and-benchmark`); `external-authorized-matrix` pulado por exigir dispatch manual.
- Workflow passou a rodar em `pull_request` (commit `c59aedc`), sem disparar a matriz externa.
- `master` segue em `21d4e75`; nenhum release, tag ou deploy publicado.

EVIDENCE: gh run view 47245031057 --json status,conclusion -> completed/success (docs/EXECUTION_STATE.md)

## V6.0 — F6-CORE inicial (em andamento, 2026-12-04)

- `src/searchlight/access/verdict.py` define `AccessKind`, famílias challenge/renderizável/terminal e erros tipados.
- `src/searchlight/access/detector.py` classifica sinais conservadores por status, headers, host de vendor e marcadores; widget isolado em página válida não bloqueia.
- `src/searchlight/access/config.py` implementa `off|detect|auto|strict`, orçamento monotônico e defaults sem solver/proxy implícito.
- `fetcher.py` classifica cada resposta antes do retorno; `web_read` não envia resposta bloqueada ao extrator nem ao cache. `strict` levanta `AccessBlockedError`; nenhum tier de evasão foi implementado.
- `PYTHONPATH=src python -m pytest -q tests/test_access_detector.py tests/test_reader.py tests/test_answer.py tests/test_evidence.py` → 58 passed.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f6-full"` → 220 passed, 1 warning opcional.
- `python -m ruff check src tests benchmarks` → All checks passed.
- `tests/fixtures/access/cases.json` versiona 16 casos positivos (12 classes de challenge/controle mais terminal/renderizável) e 20 negativos longos; `access_diagnostics` e `search_metrics` retornam configuração e contadores sanitizados sem rede por padrão.
- `AccessBudget` agora limita DNS/validação e requisições pelo mesmo orçamento monotônico; teste de expiração é hermético.
- Teste hermético demonstra cancelamento de validação lenta quando o orçamento expira.
- `PYTHONPATH=src python benchmarks/access_performance.py --samples 1000 --warmup 100` → detector válido p50 `0,5576 ms`, p95 `1,2705 ms`; baseline médio `1914,4 ms`; limite de 10% `191,44 ms`; comparação controlada `true`. Este resultado não substitui p95 ponta a ponta em CI.
- `.github/workflows/benchmark.yml` agora executa essa medição no job credential-free e publica `access-performance.json` junto do baseline; YAML validado localmente.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f6-full4"` → 259 passed, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed.
- Gate F6-CORE ainda `IN_PROGRESS`: p95 ponta a ponta em CI e probe autorizado real permanecem pendentes; `probe=true` permanece explicitamente sem rede nesta versão.

## V6.0 — F4 resiliência (em andamento, 2026-12-04)

- `NativeBackend.search()` limita pacer e cada engine ao deadline global `TOTAL_TIMEOUT`.
- `NativeBackend.federated_search()` aplica deadline global à reunião de tarefas e cancela engines lentos quando o orçamento termina.
- `tests/test_resilience.py::test_federated_search_enforces_global_deadline` injeta engines lentos e confirma `SearchError` tipado + cancelamento.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f4-full"` → 260 passed, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed.
- `SearchError` agora expõe `kind` (`timeout`, `upstream`, `empty`) e `retryable` sem incluir conteúdo sensível; federação limita concorrência a `MAX_CONCURRENCY=4`.
- `tests/test_resilience.py` cobre deadline/cancelamento, erro tipado, concorrência máxima e circuit breaker que ignora falhas repetidas; suíte → 263 passed, lint limpo.
- Carga controlada hermética confirmou pico ≤ `MAX_CONCURRENCY` e terceira chamada não atingiu engine após duas falhas.
- `ResilienceMetrics` registra `attempt`, `timeout`, `failure` e `circuit_open`; `search_metrics` agora expõe os contadores junto das métricas de acesso.
- `python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f4-full4"` → 264 passed, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed.
- `PYTHONPATH=src python benchmarks/resilience_load.py --requests 200 --concurrency 16` → 200 requisições concluídas; p50 `15,7998 ms`, p95 `17,8308 ms`, máximo `18,032 ms`, `attempt=400`; carga hermética com dois engines controlados e `MAX_CONCURRENCY=4`.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f4-full5"` → 264 passed, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed.
- F4 permanece `IN_PROGRESS`: falta retenção histórica/persistente e uma execução CI remota para transformar a evidência controlada em relatório operacional durável.
- `ResilienceHistory` adiciona snapshots JSONL limitados, escrita atômica e leitura tolerante; por padrão usa `~/.searchlight/resilience-metrics.jsonl`, com `SEARCHLIGHT_METRICS_HISTORY=false` para desativar e `SEARCHLIGHT_METRICS_HISTORY_MAX` para limitar retenção. O registro contém somente timestamp e contadores agregados.
- `tests/test_resilience.py` → 10 testes de resiliência/histórico; suíte completa → 266 passed, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed.
- F4 continua `IN_PROGRESS`: histórico local agora é self-verified; ainda falta execução CI remota e integração operacional externa, se exigida pelo ambiente de release.
- A matriz de comparação mantém adaptadores próprios para `serpapi`, `jina` e `linkup`; `tests/test_comparison.py` passou a proteger explicitamente esses nomes contra regressão. Verificação específica → 21 passed; lint limpo. Isso comprova contrato/adaptador local, não execução externa nem disponibilidade comercial.
- F3c ablação de tuning (24 consultas `doc_lookup`, holdout não tocado): baseline com pool 10 → `raw` P@5 `0,4333`, `intent` `0,3917`, `full` `0,2250`; hipótese de pool de recuperação 20 → `raw` `0,4250`, `intent` `0,3583`, `full` `0,1500`. Hipótese rejeitada; não alterada no runtime. O harness agora aceita `--retrieval-results` para reproduzir a comparação.
- Medição adicional do caminho real com `--quality-boost`: `intent` subiu para P@5 `0,4083` e MRR `0,8708` (versus `0,3917`/`0,8604` sem boost, mesmas 24 queries). O boost foi mantido; ainda fica abaixo do `raw` `0,4333` e não fecha a meta de relevância.
- Hipótese rejeitada: reranking documental por sinais superficiais de domínio/caminho/título reduziu `intent` para P@5 `0,3083` e MRR `0,6677` em 24 queries; a implementação foi revertida e não altera o runtime. Testes pós-reversão → 15 passed; lint limpo.
- Corrigida divergência no caminho `web_search_and_read`: agora ele usa `enhance_query` e `matched_categories` no mesmo padrão de `web_search`, mas mantém a consulta original na saída. Teste hermético confirma consulta enriquecida no backend, categorias aplicadas e texto original exibido; pesquisa/pipeline → 12 passed; lint limpo.
- Verificação completa após a correção → `267 passed`, 1 warning opcional; `python -m ruff check src tests benchmarks` → All checks passed; `git diff --check` sem erro.
- F7 distribuição: `python -m build --wheel --sdist --outdir work-build-final` → wheel `searchlight_mcp-4.1.0-py3-none-any.whl` e sdist `searchlight_mcp-4.1.0.tar.gz` gerados; inspeção confirmou `access/detector.py`, `processing/evidence.py`, `search/resilience.py` e `server.py` no wheel e os módulos novos no sdist. Instalação isolada `--no-deps` importou os módulos internos; import completo do servidor não foi declarado porque a instalação de `mcp` no venv encontrou lock `WinError 32` no ambiente Windows.
- Smoke instalado repetido em venv novo com `--system-site-packages`: wheel instalado, `import searchlight.server` e `import searchlight.__main__` → ok; `Scripts/searchlight.exe` → executável. O entrypoint não implementa `--help` e inicia o servidor diretamente, portanto não foi tratado como falha de pacote.
- CLI corrigido em `src/searchlight/__main__.py`: `--help` e `--version` adicionados, mantendo execução normal sem argumentos. Build `work-build-final2` e smoke do wheel instalado → ajuda exibida e versão `searchlight-mcp 4.1.0`.
- Verificação final da rodada → `267 passed`, 1 warning opcional; Ruff → All checks passed; `git diff --check` sem erro.
- Workflow credential-free atualizado: após construir o wheel, instala o artefato com `--no-deps` e executa `searchlight --help`/`searchlight --version`; YAML validado localmente com 2 jobs. A execução remota ainda não ocorreu nesta rodada.
- Docker: `Dockerfile`/`.dockerignore` adicionados; imagem `searchlight-mcp:local` construída com sucesso. Primeiro smoke encontrou `Path.home()=/nonexistent` no usuário system e foi corrigido com `HOME=/home/searchlight` e home gravável. Smoke final → versão `4.1.0`, ajuda exibida, usuário `searchlight` não-root e varredura de env sem API_KEY/TOKEN/SECRET.
- CI credential-free agora também constrói `searchlight-mcp:ci` e executa os dois smoke tests Docker (`--help`, `--version`); YAML local continua válido. A execução remota ainda não ocorreu.
- F8: adaptador oficial `google-custom-search` adicionado à matriz; exige `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`, usa `https://www.googleapis.com/customsearch/v1` e limita `num` a 10. Resposta sintética/teste → 23 passed; dry-run → `configured=false` sem variáveis e sem valores secretos; nenhuma chamada real foi feita.
- Workflow externo autorizado atualizado com secrets `GOOGLE_CSE_API_KEY`/`GOOGLE_CSE_CX`, endpoint, custo e plano do Google CSE; job credential-free não recebe essas variáveis. YAML local válido e matriz → 23 passed; execução remota pendente.
- Auditoria final da rodada: scan de valores com padrões de tokens de comprimento mínimo → nenhum valor encontrado; suíte completa → `269 passed`, 1 warning opcional; Ruff → All checks passed; `git diff --check` sem erro. Nomes de variáveis `*_API_KEY` e fixtures `test-*` não são valores secretos.

## 17. Atualização final de paridade e verificação — codex em 2026-12-04

- `web_answer` aceita `language` e `time_range`, usa `enhance_query`/`matched_categories` e mantém o contrato extrativo, sem síntese não suportada.
- Verificação local: `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp` → 279 passed, 1 warning de configuração/dependência opcional.
- `python -m ruff check src tests benchmarks scripts` → All checks passed; `git diff --check` → sem erros.
- Status honesto: F3 relevância, F4 CI/integração operacional, F6 p95 CI/probe autorizado, F7 CI remoto e F8 execução externa continuam em andamento.

## 18. Atualização F3c filtro documental — codex em 2026-12-04

- `DOC_OPTIONS` não aplica o filtro mínimo de snippet; consultas gerais permanecem com o filtro.
- Teste de regressão confirma que um snippet oficial curto (`API`) é preservado em consulta documental.
- Ablação holdout `doc_lookup` (16 consultas, recuperação atual, quality boost) → `intent` P@5 `0,3625`, MRR `0,6536`; melhoria sobre a rodada anterior (`0,3250`).
- A meta P@5 ≥ 0,70 continua aberta; esta alteração é apenas uma melhoria self-verified.

## 19. Atualização F3c canonicalização e regressão final — codex em 2026-12-04

- `canonical_url` remove portas padrão HTTP/HTTPS e preserva portas não padrão, corrigindo a divergência entre implementação e documentação de deduplicação.
- Verificação final: `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp` → 281 passed, 1 warning opcional; Ruff → All checks passed; `git diff --check` → sem erros.

## 20. Atualização multilíngue — precedência de idioma explícito — codex em 2026-12-04

- `NativeBackend` usa o idioma explícito para escolher a cadeia de motores; a detecção pelo conteúdo da query só é usada quando o idioma não foi informado.
- `zh`/`zh-*` roteia para Baidu/Bing China; idiomas explícitos não-chineses permanecem na cadeia global.
- Testes direcionados → 46 passed; o teste protege consulta inglesa com `zh-CN` e consulta chinesa com `en-US`.
- Regressão integrada após compatibilizar doubles de resiliência → 283 passed, 1 warning opcional; Ruff e `git diff --check` verdes.

## 21. Atualização SearXNG no runtime — codex em 2026-12-04

- `NativeBackend` ganhou `searxng` opcional via `SEARXNG_URL`, com endpoint `/search`, `format=json`, idioma e recência; sem variável, permanece fora da cadeia automática.
- O endpoint rejeita esquema não HTTP(S) e credenciais embutidas. Instância local auto-hospedada é permitida por ser configuração explícita do operador.
- Testes herméticos cobrem parsing, seleção e estado não configurado; probe externo autorizado ainda não foi executado.
- Verificação final da rodada → 285 passed, 1 warning opcional; Ruff e `git diff --check` verdes; wheel 4.1.0 reconstruído.
- Probe local de SearXNG em `localhost:8080` → indisponível; nenhuma chamada externa foi feita e o backend continua opcional.

## 22. Smoke operacional SearXNG — codex em 2026-12-04

- Container oficial `searxng/searxng:latest` executado localmente em `127.0.0.1:18080`, sem publicação externa.
- `/search?format=json` → HTTP 200; `web_search` via Searchlight → `native:searxng`, com idioma e recência encaminhados.
- Probe de backend explícito limitado ao endpoint configurado; regressão final → 285 passed, 1 warning opcional; Ruff/diff-check verdes.

## 23. Provedores licenciados no runtime — codex em 2026-12-04

- `src/searchlight/search/providers.py` adiciona adaptadores runtime para Tavily, Exa, Serper e Brave Search API.
- Auto mode só inclui esses provedores quando a chave existe e o nome está em `SEARCHLIGHT_LICENSED_PROVIDERS`; isso evita chamadas pagas implícitas.
- Testes herméticos cobrem payloads e normalização; nenhuma chave real foi usada. A cobertura dos demais adaptadores permanece no benchmark até promoção individual.
- A camada agora cobre Tavily, Exa, Serper, Brave Search API, Jina, Linkup, Kagi, Firecrawl e Perplexity; contratos experimentais continuam sem promoção automática.
- Verificação da fatia → 294 passed, 1 warning opcional; Ruff e `git diff --check` verdes; nenhuma API licenciada real foi chamada.

## 24. Observabilidade de provedores — codex em 2026-12-04

- `licensed_provider_status` expõe estado sanitizado dos provedores licenciados e da allowlist, sem valores de chaves ou endpoints secretos.
- Regressão final → 296 passed, 1 warning opcional; Ruff/diff-check verdes; wheel 4.1.0 reconstruído em `work-build-final7`.

## 25. Provedores configuráveis restantes — codex em 2026-12-04

- Parallel foi promovido ao runtime; LangSearch, TinyFish, Keenable, Open-WebSearch, Agent Search e Jiro usam adaptador genérico somente com endpoint explícito.
- Nenhum contrato experimental foi inferido como oficial; sem endpoint, o provedor permanece não configurado.
- Verificação → 297 passed, 1 warning opcional; Ruff/diff-check verdes; wheel 4.1.0 em `work-build-final8`.

## 26. Busca onion pública via SearXNG — codex em 2026-12-04

- `onion_search` usa a categoria `onions` do SearXNG configurado, com opt-in Tor e sem acesso direto arbitrário a hosts onion.
- Teste hermético protege a categoria; regressão final → 298 passed, 1 warning opcional; Ruff/diff-check verdes; wheel 4.1.0 em `work-build-final9`.

## 27. Catálogo documental global ampliado — codex em 2026-12-04

- `DOC_SITE_HINTS` passou a direcionar consultas documentais para domínios oficiais de Python, NumPy, pandas, Go, Node.js, Kubernetes, SQLite, Redis, RFC, WCAG, NIST e GDPR, além dos ecossistemas já cobertos.
- `recommendation` foi incluído nos termos de intenção documental; a regra continua sem efeito em consultas gerais e respeita `site:` fornecido pelo usuário.
- Verificação local: 306 testes passaram, 1 warning opcional; Ruff passou e `git diff --check` não encontrou erros.

EVIDENCE: `PYTHONPATH=src python -m pytest -q --basetemp=work/pytest-temp-final` → 306 passed (`tests/test_sites_library.py`).

- Wheel 4.1.0 reconstruído em `work-build-final11`; inspeção do pacote confirmou o catálogo documental ampliado.

EVIDENCE: `python -m build --wheel --outdir work-build-final11` → wheel gerado; smoke do ZIP → `wheel_catalog_smoke=ok`.

## 28. Ablação do caminho de produção — codex em 2026-12-04

- O harness agora permite separar expansão de recuperação (`--enhance-retrieval-query`) do boost pós-processamento.
- No holdout documental com expansão, retrieval bruto marcou P@5 `0,7250`; a variante `intent` marcou `0,6500` após deduplicação. A meta da pipeline final continua pendente.
- A deduplicação não foi removida: contar URLs repetidas aumentaria artificialmente a métrica e violaria o objetivo de resultados distintos.

EVIDENCE: `work/ablation-production-holdout.json` → 16 consultas, `raw=0,7250`, `intent=0,6500`, `relevance_status=provisional`.

## 29. Cobertura SearXNG no holdout — codex em 2026-12-04

- Repetição contra SearXNG local autorizado (`SEARXNG_URL=http://127.0.0.1:18080`) elevou a variante final `intent` para P@5 `0,7625` e MRR `0,9219` em 16 consultas documentais.
- A meta F3 P@5 ≥ `0,70` foi atingida nessa execução controlada, sem remover deduplicação. O aceite global permanece pendente de repetição no CI e de validação do dataset provisional.

EVIDENCE: `work/ablation-production-searxng-holdout.json` → `raw=0,8375`, `intent=0,7625`, média de 8,12 resultados distintos.

## 30. F6 benchmark local de acesso — codex em 2026-12-04

- 1000 amostras do detector produziram p50 `0,6213 ms`, p95 `1,2260 ms` e máximo `3,6938 ms`, contra orçamento de `191,44 ms`.
- Testes direcionados de acesso/resiliência → 63 passed; Ruff passou. CI e probe externo autorizado continuam pendentes.

EVIDENCE: `python benchmarks/access_performance.py` → p95 `1,226 ms`, dentro do orçamento de 10%.

## 31. CI reproduzível para qualidade e F6 — codex em 2026-12-04

- `.github/workflows/benchmark.yml` agora sobe SearXNG com `.github/searxng-ci-settings.yml`, verifica JSON e publica `ablation-production-searxng-ci.json` junto dos artifacts.
- A imagem do fixture foi fixada por digest para evitar alteração silenciosa da versão no CI.
- Validação local do YAML e smoke Docker passaram; execução remota desta revisão ainda não foi realizada.

EVIDENCE: `yaml.safe_load(.github/workflows/benchmark.yml)` → `yaml_ok`; fixture Docker → `searxng_ci_fixture=ok`.

## 33. CI remoto após publicação — codex em 2026-12-04

- Run `47324085335` executado no commit `22dfb13` concluiu com sucesso, incluindo SearXNG, Docker, SBOM, wheel, 307 testes e F6.
- Artifact remoto confirmou ablação `intent P@5=0,7000`, MRR `0,9271`; acesso F6 p95 `0,2544 ms`, dentro do orçamento `191,44 ms`.

EVIDENCE: `gh run view 47324085335` → `success`; artifacts baixados e validados localmente.

## 34. Adaptador runtime SerpApi — codex em 2026-12-04

- SerpApi foi adicionado ao runtime, ao status de provedores, à allowlist e ao template de ambiente; auto mode continua exigindo opt-in explícito.
- Teste hermético cobre payload oficial, recência e normalização; suíte → 308 passed, 1 warning opcional.

EVIDENCE: `tests/test_providers.py` → SerpApi `organic_results` normalizado; `pytest -q` → 308 passed.

## 35. CI remoto após SerpApi — codex em 2026-12-04

- Run `47325518069` no commit `2838ce0` concluiu com sucesso.
- Artifact remoto: `intent P@5=0,7250`, MRR `0,9271`, 16 consultas; F6 p95 `0,1747 ms` dentro do orçamento.

EVIDENCE: `gh run view 47325518069` → `success`; artifacts baixados e validados localmente.

## 32. Template seguro de ambiente — codex em 2026-12-04

- `.env.example` documenta todos os adaptadores e configurações opcionais sem valores de chaves.
- Teste dedicado verifica completude dos nomes e ausência de padrões de segredo; suíte final → 307 passed, 1 warning opcional.

EVIDENCE: `tests/test_env_example.py` → 1 passed; `PYTHONPATH=src pytest -q` → 307 passed.

- README atualizado com fluxo seguro para `.env.example`, allowlist de provedores pagos e configuração do SearXNG; nenhuma credencial adicionada.

## 36. Diagnóstico da matriz externa autorizada — 🌗 — codex em 2026-12-04

- A execução `47337664092` terminou com sucesso no modo diagnóstico (`require_comparable=false`), incluindo os jobs credential-free e externo.
- Tavily, Exa e Perplexity responderam ao dataset completo com disponibilidade `1.0`, três repetições e custo completo.
- `winner_claimable=false` porque os três planos configurados são o placeholder `0`; não há base honesta para declarar vencedor.
- O relatório agora inclui `winner_blockers`, sem expor os valores configurados, e o README explica a interpretação.

EVIDENCE: `gh run view 47337664092` → `success`; artifact externo → `winner_claimable=false`, `cost_complete=true`, `plan_status=placeholder` (`benchmarks/benchmark_compare.py`).

## 37. CI final do diagnóstico — ✅ — codex em 2026-12-04

- Commit `29d449c` está publicado em `feat/searchlight-next`.
- Run `47338603873` passou no job credential-free; o job externo foi `skipped` conforme a política de execução manual autorizada.

EVIDENCE: `gh run view 47338603873` → `verify-and-benchmark=success`, `external-authorized-matrix=skipped`.
