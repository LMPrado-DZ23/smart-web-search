# Benchmark externo autorizado

Este runbook descreve como executar a comparação do Searchlight com APIs
oficiais. Ele não solicita, armazena ou imprime credenciais. Cada provedor deve
ser usado somente com uma conta, plano, região e limite autorizados.

## 1. Fixe a política antes de executar

Registre fora do repositório:

```text
dataset: benchmarks/queries.json
K: 5
region: <região do plano>
freshness_policy: <provider-default ou regra comum>
timeout: 30s para API; 60s para resposta com pesquisa
rate_limit_policy: sequential; provider-default timeout
request_delay_seconds: 1.0 for the external workflow, unless the provider plan requires more
cost_policy: preço publicado do plano em <data>
```

Passe a parte não secreta da política no ambiente:

```powershell
$env:BENCHMARK_REGION = "us-east"
$env:BENCHMARK_FRESHNESS_POLICY = "provider-default"
$env:BENCHMARK_RATE_LIMIT_POLICY = "sequential; provider-default timeout"
$env:BENCHMARK_REQUEST_DELAY_SECONDS = "1.0"
```

## 2. Configure somente o provedor que será medido

Nunca coloque valores dessas variáveis em README, issues, logs ou relatórios.

| Provedor | Variável de chave | Endpoint opcional |
|---|---|---|
| Parallel | `PARALLEL_API_KEY` | `PARALLEL_SEARCH_ENDPOINT` |
| Brave | `BRAVE_SEARCH_API_KEY` | `BRAVE_SEARCH_ENDPOINT` |
| Tavily | `TAVILY_API_KEY` | `TAVILY_SEARCH_ENDPOINT` |
| Exa | `EXA_API_KEY` | `EXA_SEARCH_ENDPOINT` |
| Firecrawl | `FIRECRAWL_API_KEY` | `FIRECRAWL_SEARCH_ENDPOINT` |
| SearXNG | — | `SEARXNG_URL` |
| Kagi | `KAGI_API_KEY` | `KAGI_SEARCH_ENDPOINT` |
| Perplexity | `PERPLEXITY_API_KEY` | `PERPLEXITY_SEARCH_ENDPOINT` |
| Serper | `SERPER_API_KEY` | `SERPER_SEARCH_ENDPOINT` |
| SerpApi | `SERPAPI_API_KEY` | `SERPAPI_SEARCH_ENDPOINT` |
| Google Programmable Search | `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX` | `GOOGLE_CSE_SEARCH_ENDPOINT` |
| Jina | `JINA_API_KEY` | `JINA_SEARCH_ENDPOINT` |
| Linkup | `LINKUP_API_KEY` | `LINKUP_SEARCH_ENDPOINT` |
| LangSearch | `LANGSEARCH_API_KEY` | `LANGSEARCH_SEARCH_ENDPOINT` |
| TinyFish | `TINYFISH_API_KEY` | `TINYFISH_SEARCH_ENDPOINT` |
| Keenable | `KEENABLE_API_KEY` | `KEENABLE_SEARCH_ENDPOINT` |
| wrappers experimentais | `*_API_KEY` | `*_ENDPOINT` |

Use os portais oficiais listados no README. Para Open-WebSearch, Agent Search e
Jiro, confirme primeiro qual produto/contrato o nome representa.

## 3. Rode uma única API por vez

Isso mantém latência, erros e custo atribuíveis:

```powershell
$env:PYTHONPATH = "src"
$env:SEARCHLIGHT_BENCHMARK_PROVIDERS = "brave"
$env:BENCHMARK_COST_BRAVE_USD_PER_QUERY = "0.005"
$env:BENCHMARK_PLAN_BRAVE = "authorized-plan-name"
python benchmarks/benchmark_compare.py `
  --max-results 5 `
  --output reports/benchmark-brave.json
```

Repita trocando apenas o nome do provedor e a variável de custo. O valor de
custo é opcional; se não for conhecido, o relatório mantém `null` em vez de
inventar um preço.

Para habilitar uma alegação de vencedor, custo por consulta e plano precisam
ser informados para cada candidato (`BENCHMARK_COST_<PROVIDER>_USD_PER_QUERY`
e `BENCHMARK_PLAN_<PROVIDER>`). Sem esses dois campos, o provedor continua
visível na leaderboard, mas fica fora de `winner_candidates`.

Também existe um caminho público e manual pelo GitHub Actions: abra o workflow
`Searchlight reproducible benchmark`, escolha `Run workflow`, marque
`Run the authorized external-provider matrix` e informe `K`, repetições e
região. Os tokens devem estar previamente cadastrados como GitHub Actions
Secrets do repositório; o workflow nunca imprime seus valores. Deixe o filtro
de provedores vazio para executar todos os adaptadores configurados, ou informe
uma lista separada por vírgulas para uma rodada atribuível. A execução é manual
e não é disparada por push, para evitar custo inesperado.

Para que a execução manual possa formar `winner_candidates`, cadastre também
as variáveis não secretas `BENCHMARK_COST_<PROVIDER>_USD_PER_QUERY` e
`BENCHMARK_PLAN_<PROVIDER>` em Repository Variables. Sem elas, o workflow
continua produzindo o relatório e a leaderboard, mas não habilita alegação de
vencedor. O workflow também aceita esses metadados como Secrets por
compatibilidade, mas Variables é o local recomendado. O custo deve ser decimal
puro (`0`, `0.005`, `0.01`) e o plano deve ser um rótulo real (`free`, `pro`,
`team`); `0`, `unknown` e `n/a` não são nomes de plano válidos.

Endpoints customizados e o modelo opcional do Perplexity também são lidos de
Repository Variables (`<PROVIDER>_SEARCH_ENDPOINT` e `PERPLEXITY_MODEL`).
Deixe-os ausentes para usar os endpoints oficiais padrão do adaptador.

O dispatch manual oferece duas modalidades: `require_comparable=true` aplica o
gate e falha se o relatório não tiver pelo menos dois provedores com dataset
completo, plano e custo por consulta; `require_comparable=false` produz um
diagnóstico para registrar provedores configurados, ausentes ou bloqueados sem
declarar vencedor. Isso é intencional e evita transformar uma matriz parcial em
marketing.

Diagnóstico público mais recente: [run 47230192890](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47230192890).
Ele executou os 11 nomes-alvo com 10 consultas, K=5 e 3 repetições. Rate limits,
respostas que não são JSON SearXNG e provedores sem configuração permanecem
visíveis no relatório; não são convertidos em zero nem ocultados.

Para uma matriz completa, remova o filtro, mas só depois de verificar que todos
os endpoints e planos estão autorizados:

```powershell
Remove-Item Env:SEARCHLIGHT_BENCHMARK_PROVIDERS -ErrorAction SilentlyContinue
python benchmarks/benchmark_compare.py --max-results 5 --output reports/benchmark-all.json
```

Use at least three repeats and `--require-comparable` on a full matrix when the
command must fail unless the report is eligible to claim a winner:

```powershell
python benchmarks/benchmark_compare.py --max-results 5 --repeats 3 --require-comparable --output reports/benchmark-all.json
```

## 4. Critério de comparação

Um provedor só pode participar de uma conclusão de “vencedor” quando:

1. respondeu a todas as consultas do dataset;
2. usou o mesmo `K`, região, frescor e política de timeout;
3. retornou URLs e evidência suficientes para medir citações/extração;
4. teve custo e plano registrados;
5. não foi beneficiado por bypass de autenticação, paywall, CAPTCHA ou anti-bot.

`not_configured`, `blocked_by_auth`, `captcha_required` e falhas transitórias
são estados explícitos. Eles não são convertidos em pontuação zero nem
apagados do relatório.

## 5. Evidência a publicar

Publique apenas o JSON sem URLs sensíveis, conteúdo privado ou credenciais,
junto com:

- commit do código;
- SHA-256 de `queries.json`;
- timestamp UTC;
- plano/região/política de custo;
- versão do provedor/API;
- número de consultas, `K` e falhas;
- relatório bruto e resumo interpretado.

O relatório gerado pelo executor já inclui o manifesto de proveniência. Uma
execução isolada é evidência de uma rodada; superioridade permanente exige
repetição em múltiplas datas e análise estatística.
