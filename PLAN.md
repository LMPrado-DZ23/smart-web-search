# Searchlight Global Research Platform

## Goal

Evoluir o Searchlight para pesquisa global multilíngue em web aberta, deep web pública e fontes `.onion` públicas via Tor opcional, com resultados rastreáveis, leitura profunda e resiliência operacional.

## Scope and safety boundary

- In scope: HTTP/HTTPS público, proxy Tor local explicitamente habilitado, múltiplos motores, RRF, reranking opcional, deep research, cache e observabilidade.
- Out of scope: bypass de login, paywall, CAPTCHA, malware, credenciais, rede interna, SSRF e crawling ilimitado.
- Security invariant: nenhuma URL externa poderá alcançar loopback, metadata endpoint ou rede privada.

## Slices

| ID | Status | Acceptance | Verification |
|---|---|---|---|
| F1 | ✅ | Baseline reproduzível; configuração de proxy; validação segura de URLs web/onion | `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q` e smoke de import/config |
| F2 | ✅ | Busca multi-engine paralela, RRF e deduplicação determinística | testes unitários de ranking e suíte completa |
| F3 | ✅ | Reranking local leve e diversidade por domínio | testes sem dependência de modelo |
| F4 | ✅ | Ferramentas `onion_read`/`deep_research` com orçamento e fontes rastreáveis | testes mockados e suíte completa |
| F5 | ✅ | Circuit breaker, pacer por backend e telemetria existente | testes de falha/recuperação e suíte completa |
| F6 | ✅ | Documentação, configuração e pacote instalável | build, suíte completa e lint global passam |
| F7 | ✅ | Benchmark público comparável com dataset, métricas e adaptadores sem segredos | relatório Searchlight gerado; suíte, lint e build passam |
| F8 | 🌗 | Matriz pública dos 11 alvos nomeados, com adaptadores, estados `not_configured`/`not_comparable`, relatório bruto e gate de vencedor | execução claimable de todos os alvos, ou bloqueio documentado por contrato/credencial ausente; suíte, lint e workflow passam |

## Current state

- Fonte de entrada: `C:\Users\lmpra\Downloads\smart-web-search-master.zip`.
- Repositório extraído em `searchlight/`; o ZIP não contém `.git`.
- Baseline direto falhava na coleta porque `src` não estava no `PYTHONPATH`; o fluxo verificado usa instalação editável ou `PYTHONPATH=src`.
- Código já possui 7 backends, `web_search`, `web_read`, `web_search_and_read` e `search_config`.

## Evidence

- `python -m pytest -q` → 5 módulos falham na coleta com `ModuleNotFoundError: No module named 'searchlight'`.
- `rg -n "AVAILABLE_BACKENDS|def web_search|def web_read|def web_search_and_read|def search_config" src tests` → pontos de extensão identificados.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q` → 118 testes passaram; 1 warning de dependência SOCKS.
- `python -c "from searchlight.server import web_read ..."` → servidor importado, onion desabilitado por padrão e IP privado bloqueado.
- `python -m ruff check src tests benchmarks` → todos os checks passam.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q` → 122 testes passaram após RRF e reranking.
- `python -c "... NativeBackend.federated_search ..."` → API de federação e função RRF importáveis.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q` → 128 testes passaram após F4/F5.
- `python -m build` → wheel e sdist construídos com sucesso.
- `python -m ruff check src/searchlight/processing/ranking.py src/searchlight/search/resilience.py tests/test_ranking.py tests/test_resilience.py tests/test_research.py` → todos os arquivos novos passam.
- `git push origin master` → commit `72f7149` publicado em `LMPrado-DZ23/smart-web-search`.
- Runtime smoke real → busca federada retornou 3 URLs e `fetch_page(https://example.com)` retornou HTTP 200.
- Structured smoke real → `web_search_structured` retornou JSON válido, backend federado e 3 resultados.
- Multilingual benchmark → 7/7 consultas bem-sucedidas em en/pt/es/fr/zh/ja/ar, 3 resultados por consulta; média de 4.238 ms.
- `winget install --id TorProject.TorBrowser --exact --silent --accept-source-agreements --accept-package-agreements` → Tor Browser instalado.
- Smoke de transporte `.onion` via `socks5://127.0.0.1:9050` → HTTP 301→200 e 255.302 bytes recebidos da URL pública DuckDuckGo Onion.
- `onion_read(..., mode="preview")` → conteúdo retornado com método `beautifulsoup`; páginas JavaScript podem exigir renderização de navegador.
- `python -m build --wheel --outdir work-build` → wheel `searchlight_mcp-4.1.0-py3-none-any.whl` construído.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q` → 130 testes passaram; 1 warning opcional de SOCKS.
- `PYTHONUTF8=1 PYTHONPATH=src SEARCHLIGHT_BENCHMARK_PROVIDERS=searchlight python benchmarks/benchmark_compare.py --max-results 5` → relatório com manifesto em `benchmark-report-searchlight.json`; 10/10 casos `ok`, disponibilidade 1,0; média 3.363,6 ms; precision@5 0,20; recall@5/coverage 0,50; NDCG@5 0,4131; dataset SHA-256 `bc37b7e5...03bd`.
- `python -m ruff check benchmarks tests` → todos os checks passam após inclusão do comparador.
- `.github/workflows/benchmark.yml` → workflow público publicado para repetir lint, suíte, build e baseline sem credenciais; relatório sobe como artifact.
- `git push origin master` → commit `93998c2` publicou o workflow de benchmark.
- Provider matrix → adicionados Parallel, LangSearch, TinyFish, Keenable e DuckDuckGo Instant Answer; o último é classificado como fonte factual complementar, não como SERP.
- `git push origin master` → commit `85b91f9` publicou o manifesto de proveniência; relatório final referencia esse commit.
- Workflow `47228771610` → baseline e matriz externa concluídos com sucesso; Tavily, Exa e Perplexity tiveram 30/30 respostas `ok` cada.
- O relatório r3 preserva custo `0` e plano `0` como provenance, mas o novo gate rejeita `0` como nome de plano; a prova ainda não é uma alegação global.
- Workflow diagnóstico `47230192890` → 11 alvos, 10 consultas, K=5, 3 repetições; Tavily, Exa, Kagi, Perplexity e Serper responderam 30/30; Brave teve 14/30 por rate limit; Firecrawl 10/30 por rate limit; SearXNG teve 30 erros de JSON; Open-WebSearch, Agent Search e Jiro ficaram `not_configured`.
- Workflow com pacing `47231358228` → 11 alvos, 10 consultas, K=5, 3 repetições e 1 segundo entre requisições; Brave melhorou para 30/30 `ok`, mas com zero resultados normalizados; Firecrawl permaneceu 10/30 por rate limit; SearXNG permaneceu com 30 erros; Kagi 30/30 HTTP com zero resultados; os três alvos experimentais permaneceram `not_configured`. F8 continua 🌗.
- Commits `b4f93af`, `4020120`, `21a2f3f`, `00bebec` e `f58f5f7` → parser Kagi v1 em `data.search`, fallback Brave LLM Context, ciclo HTTP corrigido e diagnóstico HTTP redigido; `tests/test_comparison.py` passou com 20 testes.
- Workflow focado `47235238970` → Brave 30/30 `ok`, disponibilidade 1,0, métricas de relevância 0,0 e `context_fallback_HTTP_400` em todas as chamadas; Brave continua não aprovado para comparação.
- `SEARCHLIGHT_BENCHMARK_PROVIDERS=searchlight python benchmarks/benchmark_compare.py --limit 1 --max-results 2 --repeats 2` → duas linhas de repetição registradas, disponibilidade 1,0, média 3.968,5 ms e desvio-padrão 718,5 ms.
- `PYTHONPATH=src python benchmarks/benchmark_compare.py --dry-run` → configuração auditada sem chamadas de rede e sem exibir valores de credenciais.
- Smoke externo autorizado parcial (Tavily, Exa e Perplexity; 2/10 consultas, K=3, uma repetição) → cada provedor teve 2/2 casos `ok`; Exa e Perplexity obtiveram NDCG/precision/recall/coverage 1,0 nessa amostra, Tavily NDCG 0,3155, precision 0,3333, recall/coverage 0,5; latência média 2.335 ms, 2.546 ms e 992,5 ms, respectivamente. A amostra não é elegível para declarar vencedor global; nenhum custo foi registrado.
- Correção do comparador → `winner_claimable` exige dataset completo e pelo menos dois provedores completos; teste dedicado cobre `--limit` parcial.
- Rodada externa completa autorizada → `benchmark-report-external-tavily-exa-perplexity-2026-12-03.json`, 10/10 consultas, K=5, uma repetição, 30/30 chamadas `ok`, dataset SHA-256 `bc37b7e5...03bd`, commit `ae649cd`. Perplexity e Exa empataram em NDCG@5/recall/coverage `1,0`; Perplexity teve precision `0,94` e latência média `3.060,4 ms`; Exa precision `0,72` e latência `1.896,3 ms`; Tavily precision `0,26`, recall/coverage `0,5`, NDCG@5 `0,3692` e latência `880,9 ms`. O relatório é evidência do subconjunto, mas a nova regra estrita mantém `winner_claimable=false` porque custos e planos ficaram `null`.

## Decisions

- Acesso onion será opt-in por proxy Tor local; nunca será inferido automaticamente.
- “Global” significa cobertura multilíngue e multi-engine, não garantia de acesso a conteúdo privado ou indisponível.
- Resultados onion serão identificados separadamente e não serão misturados silenciosamente com a web aberta.
- “Gratuito/keyless” não significa ilimitado: Parallel, DuckDuckGo Instant Answer, TinyFish, LangSearch e Keenable foram documentados com suas cotas e diferenças de autenticação.

## V6.0 — F0 baseline (self-verified, 2026-12-04)

- Branch de trabalho `feat/searchlight-next` criada a partir de `master` em `21d4e75`; `master` intacta.
- Workflow `47235859069` (`21d4e75`) → `completed/success`; jobs `verify-and-benchmark` e `external-authorized-matrix` com `success`.
- `P0-2` corrigido: `tests/test_sites_library.py` lia o fixture com o encoding da locale (cp1252 no Windows) e falhava com `UnicodeDecodeError`; agora declara `encoding="utf-8"` nas duas leituras.
- `python -m pytest -q` → 151 passed **com e sem** `PYTHONUTF8=1`; `python -m ruff check src tests benchmarks` → `All checks passed`.
- Baseline congelado em `benchmark-baseline-v6.json` (run `47235859069`, dataset SHA-256 `bc37b7e5…03bd`): matriz de 11 alvos com 330 linhas, 209 `ok`, `winner_claimable=false`.
- Relatório cru sanitizado publicado: `benchmark-report-external-11-targets-2026-12-04.json`.
- Firecrawl melhorou com o retry de 429: 29/30 `ok` e 1 rate-limited (antes 10/30). Brave continua com 30/30 HTTP e zero resultados normalizados (`context_fallback_HTTP_400`).
- Ledger completo em `docs/EXECUTION_STATE.md`.

## V6.0 — F1 segurança (self-verified, 2026-12-04)

- TLS: `verify=False` só com `SEARCHLIGHT_ALLOW_INSECURE_TLS=true`; o resultado marca `tls_verified=false`.
- SSRF: DNS resolvido e validado a cada hop, redirects manuais com limite de 5 e conexão pinada ao IP validado (`Host` + `sni_hostname`).
- Cache: `web_read` separa `mode` e normaliza a URL; domínios casam por host exato/subdomínio real; auto-aprendizado não concede boost de confiança.
- Secret scan sem segredo real; casos adversariais versionados em `docs/adversarial-corpus.md`.
- `PYTHONPATH=src python -m pytest -q` → 175 passed; `python -m ruff check src tests benchmarks` → All checks passed.

## V6.0 — F2 benchmark (self-verified, 2026-12-04)

- Dataset congelado de 150 queries em `benchmarks/datasets/v6/queries.json` (40 `doc_lookup`, 30 `web_general`, 25 `pt_br`, 20 `science`, 15 `news`, 10 `documents`, 10 `resilience`), split 90/60.
- `dataset.lock.json` registra sha256, contagens, curador, proveniência e status `provisional`; o harness falha fechado quando o dataset muda sem atualizar o lock.
- Rubrica 0–3, denominador fixo, protocolo de anotação e kappa ≥ 0,70 congelados em `docs/benchmark-rubric.md`.
- Execução real: 150 queries, K=5, 1 repetição → 150/150 `ok`, disponibilidade 1,0, P@5 0,1907, NDCG@5 0,4577, latência média 4246,1 ms, `winner_claimable=false` (`benchmark-report-v6-searchlight.json`).
- Relevância provisória: sem dois anotadores independentes, o gate de ranking continua bloqueado.

## V6.0 — F3a retrieval (em andamento, 2026-12-04)

- Pipeline comum em `processing/pipeline.py` (`deduplicate → filter → rerank → boost`) usado por `web_search`, `web_search_structured` e `web_search_and_read`; dedup agora canonicaliza URL (case, fragmento, barra final, porta padrão).
- Ablação em `benchmarks/ablation.py` sobre o dataset travado (mesmo pool de candidatos por query): `raw`, `dedup`, `dedup_filter`, `full`.
- Resultado no holdout `doc_lookup` (16 queries, K=5), URLs canonicalizadas antes do score: `raw` P@5 0,3500 / MRR 0,7500; `full` 0,2250 / 0,5611; `intent` 0,3250 / 0,6632.
- Política por intenção (`64900c9`): consultas de documentação não passam por rerank e usam cap 10 por domínio. Tuning: `full` 0,2417 → `intent` 0,4167 (P@5) e MRR 0,5386 → 0,8139.
- S10/S11 mitigados, S12 corrigido (a métrica contava página duplicada como dois acertos).
- **Meta bloqueante P@5 ≥ 0,70 em `doc_lookup` não atingida**; relevância provisória mantém o gate de ranking bloqueado.

## Next action

F3c (V6.0): reduzir a perda residual do `filter` em consultas de documentação, implementar
chunks + resposta extrativa com evidência (`web_answer` só depois de pronto) e repetir a
medição no tuning. Até lá, F3 permanece IN_PROGRESS e nenhuma superioridade global é declarada.
