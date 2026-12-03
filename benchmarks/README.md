# Searchlight benchmark

Run a public-web smoke benchmark across several languages:

```powershell
$env:PYTHONPATH = "src"
python benchmarks/benchmark_search.py --limit 7 --output benchmark-report.json
```

The report measures query success rate, latency, result count, and domain
diversity. It does not claim a competitor comparison unless a separate adapter
and the same query set are configured. Never put API keys in benchmark files or
reports.
