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
| F3 | 🌗 | Retrieval completo: ranking, chunks e resposta extrativa com evidência; meta de relevância ainda bloqueante | testes de pipeline/evidência, lint e ablação tuning/holdout |
| F4 | 🌗 | Resiliência: timeout global, concorrência limitada, circuit breaker, pacer, cache e falhas tipadas | testes de falha injetada, cancelamento global, carga controlada, recuperação e suíte completa |
| F5 | ✅ | Circuit breaker, pacer por backend e telemetria existente | testes de falha/recuperação e suíte completa |
| F6 | 🌗 | Acesso seguro com classificação de bloqueios e limites; probe real/CI ainda pendentes | corpus, testes locais, benchmark controlado; falta p95 CI e probe autorizado |
| F7 | 🌗 | Distribuição reproduzível: wheel/sdist, CLI, Docker não-root, instalação limpa e SBOM | build, smoke local, SBOM CycloneDX e suíte passam; CI remoto ainda pendente |
| F8 | 🌗 | Matriz pública dos alvos nomeados, com adaptadores, estados `not_configured`/`not_comparable`, relatório bruto e gate de vencedor | execução claimable de todos os alvos, ou bloqueio documentado por contrato/credencial ausente; suíte, lint e workflow passam |

## Current state

- Fonte de entrada: `C:\Users\lmpra\Downloads\smart-web-search-master.zip`.
- Repositório extraído em `searchlight/`; o ZIP não contém `.git`.
- Baseline direto falhava na coleta porque `src` não estava no `PYTHONPATH`; o fluxo verificado usa instalação editável ou `PYTHONPATH=src`.
- Código possui backends nativos keyless e o backend opcional oficial `google_cse`, além de `web_search`, `web_read`, `web_search_and_read` e `search_config`.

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

## V6.0 — Google CSE runtime (self-verified, 2026-12-04)

- `NativeBackend` ganhou o backend opcional `google_cse`, usando somente o endpoint oficial Custom Search JSON API.
- `auto` só inclui Google CSE quando `GOOGLE_CSE_API_KEY` e `GOOGLE_CSE_CX` existem; sem configuração, a cadeia permanece compatível com o comportamento anterior.
- Seleção explícita disponível por `SEARCHLIGHT_BACKEND=google_cse` ou `search_config(action="set_backend", backend="google_cse")`.
- Testes herméticos cobrem ausência de credenciais, seleção explícita e payload/normalização do endpoint; nenhuma chamada real ou chave real foi usada.
- Suíte completa → `272 passed, 1 warning`; Ruff → `All checks passed`.

EVIDENCE: `$env:PYTHONPATH='src'; pytest -q --basetemp=work/pytest-temp` → `272 passed` (`tests/test_resilience.py`).
EVIDENCE: `python -m ruff check src tests` → `All checks passed` (`src/searchlight/search/native.py`).

## V6.0 — F3c hipótese de expansão na ablação (rejeitada, 2026-12-04)

- Foi testado se `--quality-boost` deveria expandir a consulta antes da recuperação, para imitar todo o caminho de produção.
- No holdout `doc_lookup` (16 consultas, dataset SHA-256 mantido), a expansão produziu `intent` P@5 `0,3000` / MRR `0,6927`; a variante sem expansão, na rodada comparável, produziu P@5 `0,3250` / MRR `0,5958`.
- Como o harness foi desenhado para isolar o pós-processamento e a expansão não demonstrou ganho consistente, a mudança foi revertida. O runtime continua expandindo consultas no caminho MCP; a ablação continua medindo somente o efeito do boost de sites.
- Teste de regressão e suíte completa após a reversão → `272 passed`; Ruff e `git diff --check` passaram.

EVIDENCE: `python benchmarks/ablation.py --category doc_lookup --split holdout --limit 16 --max-results 10 --quality-boost` → `intent P@5=0,3000`, `MRR=0,6927` (rodada exploratória; não baseline).
EVIDENCE: `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp` → `272 passed`.

## V6.0 — F3c direcionamento de documentação oficial (self-verified, 2026-12-04)

- `sites_library.enhance_query` agora adiciona um `site:` apenas para termos documentais e ecossistemas com domínio oficial inequívoco (FastAPI, SQLAlchemy, Pydantic, HTTPX, Requests, Rust, TypeScript, React, Docker, Git, PostgreSQL, OpenAPI e JSON Schema).
- A regra preserva a consulta original, não substitui um `site:` já informado e não concede acesso a conteúdo privado; é somente uma dica para motores públicos.
- Casos unitários verificam FastAPI, Dockerfile e respeito ao escopo `site:example.com`; suíte completa → `274 passed`, 1 warning opcional; Ruff → `All checks passed`.
- O ganho de relevância ainda precisa ser medido em execução controlada com recuperação fixa e holdout; não declarar a meta P@5 ≥ 0,70 nesta etapa.

EVIDENCE: `enhance_query("FastAPI OAuth2 JWT tutorial")` → inclui `site:fastapi.tiangolo.com`; `enhance_query("Dockerfile reference documentation")` → inclui `site:docs.docker.com` (`src/searchlight/sites_library.py`).
EVIDENCE: `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp` → `274 passed`.

## V6.0 — F3c tokenização robusta (self-verified, 2026-12-04)

- A detecção de intenção documental passou a tokenizar Unicode em vez de separar somente por espaços; consultas como `FastAPI, documentation` mantêm o direcionamento oficial.
- Teste dedicado adicionado; biblioteca → `34 passed`; suíte completa → `275 passed`, 1 warning opcional; Ruff e `git diff --check` limpos.

EVIDENCE: `enhance_query("FastAPI, documentation")` → inclui `site:fastapi.tiangolo.com`; `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp` → `275 passed`.

## V6.0 — F7 SBOM (self-verified, 2026-12-04)

- Adicionado `scripts/generate_sbom.py`, gerador determinístico CycloneDX 1.5 baseado nas distribuições instaladas; o serial é derivado do conteúdo e a ordenação é estável.
- O workflow credential-free gera `searchlight-sbom.json` após instalar o wheel e publica o arquivo junto dos relatórios.
- Smoke local → `159` componentes, `CycloneDX 1.5`; teste hermético de determinismo; suíte completa → `276 passed`, Ruff → `All checks passed`.
- F7 segue `IN_PROGRESS` somente porque a execução remota do workflow ainda não ocorreu nesta rodada.

EVIDENCE: `python scripts/generate_sbom.py --output work/searchlight-sbom.json` → `Wrote 159 components`; `tests/test_sbom.py` → 1 passed.

## V6.0 — busca multilíngue no runtime (self-verified, 2026-12-04)

- Corrigida a divergência em que o parâmetro MCP `language` era aceito, mas não chegava aos motores nativos.
- `web_search`, `web_search_structured` e `web_search_and_read` agora propagam tags BCP-47 conservadoras para headers `Accept-Language`; o contexto é isolado por tarefa concorrente e valores inválidos são descartados.
- Google CSE também recebe o header de idioma; nenhuma credencial ou chamada externa foi usada nesta validação.
- Testes de normalização, proteção contra header injection e isolamento de contexto; suíte completa → `278 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_search.py` → idioma `pt-BR` normalizado para `pt-br`, injeção rejeitada e contexto restaurado; `src/searchlight/server.py` → três ferramentas propagam `language`.

## V6.0 — recência no runtime (self-verified, 2026-12-04)

- Corrigida a divergência em que `time_range` participava do cache, mas não era aplicado à recuperação nativa.
- `day/week/month/year` agora são normalizados por contexto de tarefa e enviados onde os motores expõem filtro público: Google CSE (`dateRestrict=d1/w1/m1/y1`), DuckDuckGo (`df`) e Brave (`time`). Valores inválidos não alteram a busca.
- Testes cobrem normalização, isolamento de contexto e payload oficial Google CSE; suíte completa → `279 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_resilience.py` → Google CSE com `time_range="week"` envia `dateRestrict="w1"`; `tests/test_search.py` → contexto restaura `None` após a tarefa.

## V6.0 — superfície estruturada completa (self-verified, 2026-12-04)

- `web_search_structured` agora aceita e encaminha `language` e `time_range`, alinhando seu contrato com `web_search` e `web_search_and_read`.
- Teste de pesquisa estruturada verifica que `pt-BR` e `week` chegam ao helper de fallback; suíte completa → `279 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_research.py::test_structured_search_returns_stable_json` → argumentos `language`/`time_range` observados no backend fake.

## V6.0 — paridade de qualidade estruturada (self-verified, 2026-12-04)

- `web_search_structured` agora usa `enhance_query` antes da recuperação e aplica `matched_categories` no mesmo pipeline de `web_search`/`web_search_and_read`.
- O envelope continua exibindo a consulta original, enquanto o backend recebe a consulta expandida.
- Teste hermético confirma `Python → Python official` no backend e a saída permanece `Python`; suíte completa → `279 passed`, Ruff → `All checks passed`.

EVIDENCE: `tests/test_research.py::test_structured_search_returns_stable_json` → consulta expandida observada e consulta original preservada.

## Decisions

- Acesso onion será opt-in por proxy Tor local; nunca será inferido automaticamente.
- “Global” significa cobertura multilíngue e multi-engine, não garantia de acesso a conteúdo privado ou indisponível.

## V6.0 — paridade de `web_answer` (self-verified, 2026-12-04)

- `web_answer` agora aceita `language` e `time_range`, aplica a mesma expansão de consulta e categorias de qualidade das demais buscas e preserva a resposta exclusivamente extrativa com fonte e intervalo de caracteres.
- Teste hermético verifica que idioma/recência chegam ao backend e que a consulta original continua sendo a exibida ao usuário.
- Verificação local final: 279 testes passaram; Ruff e `git diff --check` passaram.
- O gate de relevância P@5 ≥ 0,70, CI remoto, probes reais autorizados e matriz externa com credenciais continuam pendentes; nenhuma superioridade global é declarada.

## V6.0 — F3c filtro documental (self-verified, 2026-12-04)

- Consultas documentais deixam de aplicar o filtro mínimo de 20 caracteres no snippet; páginas oficiais podem retornar assinaturas ou descrições curtas válidas.
- A mudança é limitada a `DOC_OPTIONS`; consultas gerais continuam filtradas.
- Ablação holdout `doc_lookup`, 16 consultas, mesma recuperação: `intent` com qualidade passou a P@5 `0,3625` / MRR `0,6536`; a rodada anterior registrava P@5 `0,3250`.
- O resultado é melhoria parcial, não fechamento do gate: a meta P@5 ≥ 0,70 permanece não atingida.

## V6.0 — F3c canonicalização de URL (self-verified, 2026-12-04)

- `canonical_url` agora remove portas padrão (`http:80` e `https:443`) sem remover portas não padrão; isso alinha a deduplicação com o contrato documentado e reduz duplicatas entre motores.
- Testes cobrem porta padrão e não padrão; suíte total após a alteração: 281 testes passaram, Ruff e `git diff --check` passaram.

## V6.0 — busca multilíngue: precedência explícita (self-verified, 2026-12-04)

- O parâmetro `language` agora controla também a seleção de cadeia: `zh`/`zh-*` usa Baidu/Bing China; qualquer idioma explícito não-chinês usa a cadeia global; sem parâmetro, a detecção automática permanece ativa.
- Isso cobre consultas transliteradas ou em script compartilhado, nas quais a detecção pelo texto não é suficiente.
- Testes cobrem `zh-CN` sobre consulta em inglês e `en-US` sobre consulta chinesa; verificação direcionada: 46 testes passaram e Ruff passou.
- Verificação integrada após atualizar os doubles de resiliência: suíte completa → 283 testes passaram, 1 warning opcional; Ruff e `git diff --check` passaram.

## V6.0 — SearXNG opcional no runtime (em andamento, 2026-12-04)

- Backend `searxng` adicionado ao runtime usando apenas a API JSON pública da instância configurada em `SEARXNG_URL`.
- O backend é opt-in, suporta idioma/recência, limita o resultado a `max_results`, valida esquema HTTP(S) e rejeita credenciais embutidas; instâncias locais auto-hospedadas continuam possíveis.
- Testes herméticos cobrem estado não configurado, seleção automática, validação de endpoint e parsing da resposta JSON.
- Falta apenas uma execução contra uma instância SearXNG autorizada para confirmar compatibilidade operacional de uma implantação específica; nenhum endpoint externo foi chamado nesta rodada.
- Verificação final da integração: suíte → 285 testes passaram, 1 warning opcional; Ruff e `git diff --check` passaram; wheel 4.1.0 reconstruído em `work-build-final5`.
- Probe local autorizado em `http://localhost:8080/search?format=json&q=searchlight` → serviço indisponível; a ausência foi registrada sem alterar o estado `opt-in` nem tentar endpoint externo.

## V6.0 — SearXNG smoke operacional (self-verified, 2026-12-04)

- Instância oficial `searxng/searxng:latest` executada somente em `127.0.0.1:18080`, com configuração local de smoke e sem exposição externa.
- Endpoint SearXNG respondeu HTTP 200 em JSON; o caminho MCP `web_search` respondeu com `native:searxng` e encaminhou `language=pt-br`/`time_range=week`.
- Backend explícito agora faz probe apenas do endpoint selecionado e preserva o nome real do backend, evitando probes externos desnecessários.
- Suíte final → 285 testes passaram, 1 warning opcional; Ruff e `git diff --check` passaram.

## V6.0 — provedores licenciados no runtime (em andamento, 2026-12-04)

- Runtime ganhou adaptadores oficiais opcionais para Tavily, Exa, Serper e Brave Search API, com normalização para `SearchResult`, idioma/recência quando o contrato suporta e isolamento de falhas.
- Chaves são lidas somente do ambiente; `SEARCHLIGHT_LICENSED_PROVIDERS` é uma allowlist obrigatória para inclusão automática, evitando tráfego cobrável acidental. Seleção explícita continua disponível por backend.
- Testes herméticos cobrem payloads, normalização, ausência de chave e allowlist; nenhuma chave real foi usada.
- A integração ainda está parcial: faltam adaptadores runtime para os demais provedores do benchmark e execução real autorizada de cada API.
- A camada cobre agora Tavily, Exa, Serper, Brave Search API, Jina, Linkup, Kagi, Firecrawl e Perplexity; os alvos experimentais com contrato não identificado continuam apenas no benchmark.
- Verificação da fatia → 294 testes passaram, 1 warning opcional; Ruff e `git diff --check` passaram. Nenhuma API licenciada real foi chamada.

## V6.0 — observabilidade de provedores licenciados (self-verified, 2026-12-04)

- Nova ferramenta MCP `licensed_provider_status` informa somente `configured`, `enabled_for_auto`, nome do provedor e nome da variável de credencial; nunca retorna valores de chaves.
- Verificação final da rodada → 296 testes passaram, 1 warning opcional; Ruff e `git diff --check` passaram; wheel 4.1.0 reconstruído em `work-build-final7`.

## V6.0 — provedores configuráveis restantes (self-verified, 2026-12-04)

- Runtime adiciona Parallel e adaptadores genéricos opt-in para LangSearch, TinyFish, Keenable, Open-WebSearch, Agent Search e Jiro; os genéricos exigem endpoint explícito, pois o contrato público não foi identificado de forma única.
- Auto mode só inclui esses nomes quando chave, endpoint (quando obrigatório) e allowlist estão presentes.
- Verificação final → 297 testes passaram, 1 warning opcional; Ruff/diff-check verdes; wheel 4.1.0 reconstruído em `work-build-final8`.

## V6.0 — busca onion pública via SearXNG (self-verified, 2026-12-04)

- Nova ferramenta MCP `onion_search` consulta somente a categoria `onions` da instância SearXNG configurada; exige o opt-in Tor/onion já existente e `SEARXNG_URL`.
- Não acessa hosts `.onion` arbitrários, não faz crawling e não contorna autenticação, paywalls, CAPTCHA ou outros controles.
- Teste hermético confirma `categories=onions`; suíte final → 298 testes passaram, 1 warning opcional; Ruff/diff-check verdes; wheel em `work-build-final9`.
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

## F3c verification

- `src/searchlight/processing/evidence.py` implements chunking with source offsets, lexical evidence selection and extractive answers; `web_answer` returns only source sentences with URL and character ranges.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f3c-target" tests/test_answer.py tests/test_evidence.py` → 13 passed.
- `PYTHONUTF8=1 PYTHONPATH=src python -m pytest -q --basetemp="$env:TEMP\searchlight-pytest-f3c-full"` → 211 passed, 1 warning.
- `python -m ruff check src tests benchmarks` → All checks passed.
- A meta bloqueante P@5 ≥ 0,70 continua não atingida; a ablação tuning ainda mostra perda no filtro.
- Hipótese rejeitada: reduzir o limiar de snippet para consultas de documentação levou `intent` de P@5 0,3583 para 0,3333 no tuning; a alteração foi revertida e não entra no baseline.
- F6-CORE parcial → detector tipado, corpus versionado (16 positivos/20 negativos), `access_diagnostics` e `search_metrics`, integração antes de extração/cache e `AccessBudget` monotônico para DNS/HTTP; `strict` rejeita com `AccessBlockedError`, enquanto `auto/detect/off` preservam classificação sem evasão. Cancelamento hermético demonstrado; medição controlada p95 `1,2705 ms` contra orçamento de `191,44 ms`; suíte → 259 passed; lint limpo. O gate completo ainda exige p95 ponta a ponta em CI e probe autorizado real.
- O workflow credential-free passa a executar `benchmarks/access_performance.py` e publicar `access-performance.json`; YAML validado localmente. A execução CI ainda precisa ocorrer para fechar a evidência remota.
- F4 agora expõe métricas sanitizadas de `attempt`, `timeout`, `failure` e `circuit_open` em `search_metrics`; carga hermética de 200 requisições (`concurrency=16`) → p50 `15,7998 ms`, p95 `17,8308 ms`, máximo `18,032 ms`, `attempt=400`. `ResilienceHistory` persiste snapshots agregados em JSONL limitado e configurável, sem consultas/URLs/segredos; suíte completa → 266 passed, lint limpo. F4 ainda requer execução CI remota.
- F8: a matriz possui adaptadores próprios para SerpApi, Jina e Linkup, protegidos por teste explícito (`tests/test_comparison.py` → 21 passed). A execução externa continua dependente de credenciais, contratos/endpoints autorizados, custos e política de rate limit; nenhum vencedor é declarado.
- F3c: ablação de tuning com 24 consultas testou pool de recuperação 20 antes do limite 10; `intent` caiu de P@5 `0,3917` para `0,3583` e `full` de `0,2250` para `0,1500`. Hipótese rejeitada e não aplicada ao runtime; `benchmarks/ablation.py` ganhou `--retrieval-results` para reprodução. Testes/lint seguem verdes.
- F3c: o harness também mede `--quality-boost`, reproduzindo o caminho real; em 24 consultas `doc_lookup`, `intent` foi de P@5 `0,3917`/MRR `0,8604` para `0,4083`/`0,8708`. O boost permanece habilitado, sem declarar a meta P@5 ≥ 0,70.
- Hipótese rejeitada em F3c: reranking documental por sinais de URL/título caiu para P@5 `0,3083`/MRR `0,6677`; código revertido após teste em tuning e suíte parcial verde.
- Corrigida divergência de qualidade em `web_search_and_read`: o caminho de pesquisa/leitura agora aplica a mesma expansão e boost de qualidade de `web_search`, sem alterar a consulta original exibida. Teste hermético e lint passaram.
- Verificação final da rodada: suíte completa → 267 passed, 1 warning opcional; lint e `git diff --check` verdes.
- F7: wheel/sdist 4.1.0 construídos em `work-build-final`; conteúdo dos módulos novos verificado e imports internos do wheel aprovados em venv isolado. Import completo do servidor depende de instalar `mcp`; tentativa encontrou lock de arquivo (`WinError 32`) no venv Windows e permanece não declarada como aprovação.
- F7 smoke instalado repetido com venv novo e dependências do host: `searchlight.server`, `searchlight.__main__` e `Scripts/searchlight.exe` verificados. O console inicia MCP diretamente e não possui modo `--help`.
- F7 CLI melhorado: `searchlight --help` e `searchlight --version` agora funcionam no wheel instalado; versão verificada `4.1.0`; suíte final → 267 passed e lint limpo.
- CI F7 reforçado: job credential-free agora instala o wheel recém-construído e executa os smoke tests do CLI; YAML local válido. Falta execução remota para fechar a evidência CI.
- F7 Docker: imagem não-root com contexto reduzido, HOME gravável e sem segredos embutidos; build e smoke locais aprovados (`--help`, `--version`).
- CI F7 inclui build e smoke da imagem Docker no job sem credenciais; YAML validado localmente, aguardando execução remota.
- F8 ampliado com adaptador oficial Google Programmable Search/Custom Search JSON (`GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`), parser testado e estado `not_configured` seguro no dry-run; execução externa continua dependente de credenciais autorizadas.
- F8 Google CSE propagado ao workflow autorizado com variáveis de credencial, endpoint, custo e plano; YAML e testes locais aprovados, sem execução externa nesta rodada.
- Auditoria de segurança e regressão: nenhum valor de token/chave encontrado; suíte final → 269 passed; lint/diff check verdes.

## Next action

F3c (V6.0): reduzir a perda residual do `filter` em consultas de documentação e repetir a
medição no tuning/holdout. Chunks/`web_answer` estão self-verified; a meta P@5 ≥ 0,70 continua
pendente. F3 permanece IN_PROGRESS e nenhuma superioridade global é declarada.

## V6.0 — CI remoto após publicação — self-verified, 2026-12-04

- Commit `22dfb13` foi publicado em `origin/feat/searchlight-next`.
- Workflow `47324085335` concluiu com sucesso: lint, 307 testes, F6, fixture SearXNG, ablação, wheel/CLI, SBOM, Docker e baseline sem credenciais.
- Artifact remoto confirmou `intent P@5=0,7000`, MRR `0,9271` em 16 consultas documentais; F6 remoto confirmou p95 `0,2544 ms` contra orçamento `191,44 ms`.
- O dataset continua `relevance_status=provisional`; nenhum vencedor global foi declarado.

EVIDENCE: `gh run view 47324085335` → `success`, `headSha=22dfb13`; artifact `ablation-production-searxng-ci.json` → `intent P@5=0,7000`, `MRR=0,9271`.

## V6.0 — adaptador runtime SerpApi — self-verified, 2026-12-04

- SerpApi foi promovida da comparação para o runtime: `SERPAPI_API_KEY`, endpoint oficial configurável, filtro de recência e normalização de `organic_results`.
- O backend `serpapi` está disponível para seleção explícita e auto-federação somente quando a chave e `SEARCHLIGHT_LICENSED_PROVIDERS=serpapi` estão presentes.
- `.env.example`, `licensed_provider_status` e README documentam o 17º adaptador licenciado.
- Suíte completa após a promoção → 308 passed, 1 warning opcional; Ruff/diff-check verdes.

EVIDENCE: `tests/test_providers.py` → adaptador SerpApi normaliza resultado e `qdr:w`; `PYTHONPATH=src pytest -q` → 308 passed.

## V6.0 — CI remoto após SerpApi — self-verified, 2026-12-04

- Workflow `47325518069` executou no commit `2838ce0` e concluiu com sucesso após a promoção do SerpApi.
- Artifact confirmou ablação SearXNG `intent P@5=0,7250`, MRR `0,9271` em 16 consultas; F6 p95 `0,1747 ms`, dentro do orçamento.
- O README remoto e o wheel/CLI/Docker/SBOM continuam aprovados; a matriz externa licenciada permanece opt-in e não foi executada com chaves reais nesta rodada.

EVIDENCE: `gh run view 47325518069` → `success`, `headSha=2838ce0`; artifacts → `intent P@5=0,7250`, `F6 p95=0,1747 ms`.

## V6.0 — catálogo documental global ampliado (self-verified, 2026-12-04)

- `DOC_SITE_HINTS` agora cobre Python, NumPy, pandas, Go, Node.js, Rust, TypeScript, React, Docker, Kubernetes, Git, PostgreSQL, SQLite, Redis, OpenAPI, JSON Schema, RFC, WCAG, NIST e GDPR.
- A classificação passou a reconhecer `recommendation` como intenção documental; consultas gerais sem marcador documental não recebem `site:`.
- Testes específicos cobrem oito ecossistemas oficiais adicionais; suíte final nesta rodada → 306 passed, 1 warning opcional; Ruff e `git diff --check` passaram.
- A meta de relevância P@5 ≥ 0,70 continua bloqueada porque a recuperação e a cobertura de motores externos ainda precisam de medição independente; não há alegação de vencedor global.

EVIDENCE: `PYTHONPATH=src python -m pytest -q --basetemp=work/pytest-temp-final` → 306 passed, 1 warning.
EVIDENCE: `python -m ruff check src tests benchmarks scripts` → All checks passed; `git diff --check` → sem erros.

- Wheel 4.1.0 reconstruído em `work-build-final11`; inspeção do artefato confirmou `sites_library.py` com `rfc-editor.org` e `recommendation`.

EVIDENCE: `python -m build --wheel --outdir work-build-final11` → `searchlight_mcp-4.1.0-py3-none-any.whl`; smoke ZIP → `wheel_catalog_smoke=ok`.

## V6.0 — ablação do caminho de produção — self-verified, 2026-12-04

- `benchmarks/ablation.py` ganhou `--enhance-retrieval-query`, separado de `--quality-boost`, para medir explicitamente a expansão oficial usada pelo runtime sem alterar o benchmark padrão.
- Holdout `doc_lookup`, 16 consultas, 10 candidatos, com expansão e qualidade: retrieval bruto atingiu P@5 `0,7250` / MRR `0,9375`; a política `intent` após deduplicação ficou em P@5 `0,6500` / MRR `0,8906`.
- A queda é causada por consultas com menos de cinco URLs distintas após deduplicação; a deduplicação permanece obrigatória para não contar a mesma página várias vezes. O resultado não fecha a meta F3 P@5 ≥ `0,70` para a pipeline final.
- O relatório é provisório: dataset possui `relevance_status=provisional` e a execução dependeu de motores públicos que registraram falhas transitórias de rede/rate limit.

EVIDENCE: `python benchmarks/ablation.py --category doc_lookup --split holdout --quality-boost --enhance-retrieval-query --output work/ablation-production-holdout.json` → 16 consultas; `raw=0,7250`, `intent=0,6500` (`work/ablation-production-holdout.json`).

## V6.0 — cobertura SearXNG no holdout — self-verified, 2026-12-04

- Repetição contra a instância SearXNG local autorizada em `http://127.0.0.1:18080`, com `SEARXNG_URL` explícito, expansão documental e quality boost.
- Holdout `doc_lookup` (16 consultas): retrieval bruto P@5 `0,8375` / MRR `0,9688`; variante `intent` P@5 `0,7625` / MRR `0,9219`, com média de `8,12` resultados distintos.
- A meta F3 P@5 ≥ `0,70` foi atingida nesta execução controlada para a pipeline `intent`; o resultado ainda é local/provisório, pois o dataset está marcado como provisional e falta repetição no CI.
- Falhas transitórias de Brave/Baidu foram isoladas pelo mecanismo federado; a execução terminou com resultados e sem contornar controles de acesso.

EVIDENCE: `SEARXNG_URL=http://127.0.0.1:18080 python benchmarks/ablation.py --category doc_lookup --split holdout --quality-boost --enhance-retrieval-query --output work/ablation-production-searxng-holdout.json` → `intent P@5=0,7625`, `MRR=0,9219` (`work/ablation-production-searxng-holdout.json`).

## V6.0 — F6 benchmark local de acesso — self-verified, 2026-12-04

- Benchmark com 1000 amostras do detector tipado: p50 `0,6213 ms`, p95 `1,2260 ms`, máximo `3,6938 ms`.
- O orçamento de 10% da média de busca é `191,44 ms`; o p95 ficou dentro do orçamento e não houve rede externa nem tentativa de evasão.
- Testes direcionados de acesso e resiliência → 63 passed; Ruff passou.
- F6 continua aguardando repetição no CI e probe externo autorizado para fechar o gate operacional.

EVIDENCE: `python benchmarks/access_performance.py` → `p95_ms=1,226`, `ten_percent_budget_ms=191,44`, `within_ten_percent_of_baseline_mean=true`.
EVIDENCE: `PYTHONPATH=src pytest -q tests/test_access_detector.py tests/test_resilience.py` → 63 passed.

## V6.0 — CI reproduzível para qualidade e F6 — self-verified, 2026-12-04

- O workflow credential-free agora sobe um fixture SearXNG com configuração versionada, valida o endpoint JSON e executa a ablação `doc_lookup` com expansão oficial; o relatório é publicado como artifact.
- O mesmo workflow já executava o benchmark F6; a nova etapa mantém ausência de chaves de provedores licenciados.
- YAML dos workflows/configuração validado localmente; smoke Docker local em porta isolada confirmou `searxng_ci_fixture=ok`.
- A execução remota ainda precisa ocorrer para transformar a mudança em evidência CI.
- A imagem do fixture foi fixada por digest (`sha256:86536739...`) para evitar drift silencioso de `latest`.

EVIDENCE: `python -c "import yaml; ..."` → `yaml_ok`; `docker run ... searxng/searxng:latest` + `/search?...format=json` → `searxng_ci_fixture=ok`.

## V6.0 — template seguro de ambiente — self-verified, 2026-12-04

- `.env.example` documenta os 16 provedores, endpoints deployment-specific, Google CSE, SearXNG, allowlist licenciada e opt-in Tor, sempre com valores vazios ou placeholders não secretos.
- Teste de segurança verifica que todas as variáveis de adaptadores estão documentadas e que padrões de chaves reais não aparecem no template.
- Suíte completa após a alteração → 307 passed, 1 warning opcional; Ruff/diff-check verdes.

EVIDENCE: `PYTHONPATH=src pytest -q --basetemp=work/pytest-temp-final3` → 307 passed; `tests/test_env_example.py` → template sem segredo real.

- README agora referencia o template seguro, explica que ele não é carregado automaticamente, documenta a allowlist de tráfego pago e o uso de SearXNG auto-hospedado.

EVIDENCE: `rg -n "\.env.example|SEARCHLIGHT_LICENSED_PROVIDERS|SEARXNG_URL" README.md` → instruções presentes sem valores de credenciais.

## V6.14 — matriz externa autorizada e diagnóstico de comparabilidade — 🌗, 2026-12-04

- A matriz autorizada foi executada para Tavily, Exa e Perplexity, com dataset completo, K=5 e 3 repetições por consulta/provedor.
- Execução remota `47337664092` concluiu o job credential-free e o job externo com sucesso quando `require_comparable=false`; os três provedores tiveram disponibilidade 1,0 e custo completo.
- A reivindicação de vencedor permanece bloqueada corretamente porque os três metadados de plano no GitHub foram classificados como placeholder `0`; nenhum vencedor foi declarado.
- `winner_blockers` foi adicionado ao relatório para diagnosticar cobertura, custos e plano sem serializar valores sensíveis; teste cobre o contrato.
- Aceite desta fatia: relatório publicado, bloqueio explícito, nenhum segredo exposto. Fechamento 10/10 ainda depende de nomes reais de plano e nova execução com `require_comparable=true`.

EVIDENCE: `gh run view 47337664092` → `success`; artifact `searchlight-external-benchmark-803fb0a...` → 3 provedores, disponibilidade `1.0`, `cost_complete=true`, `winner_claimable=false`, planos placeholder (`work/external-report-47337664092/benchmark-report-external.json`).
EVIDENCE: `python -m pytest -q tests/test_comparison.py` → 23 passed; `python -m ruff check benchmarks/benchmark_compare.py tests/test_comparison.py` → All checks passed.

## V6.15 — CI final do commit publicado — ✅ self-verified, 2026-12-04

- Commit `29d449c` foi publicado em `feat/searchlight-next`.
- Run `47338603873` concluiu com sucesso o job credential-free; a matriz externa foi `skipped` por ser restrita a `workflow_dispatch` com secrets autorizados.

EVIDENCE: `gh run view 47338603873` → `verify-and-benchmark=success`, `external-authorized-matrix=skipped`.
