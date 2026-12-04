# Adversarial corpus — Security (F1)

Versioned registry of the adversarial cases exercised by the test suite. Each row points to
the test that proves the behaviour; a case without a test is a gap, not coverage.

| # | Case | Expected behaviour | Test |
|---|---|---|---|
| 1 | Non-HTTP(S) schemes (`file:`, `javascript:`, `data:`, `ftp:`) | rejected before any request | `tests/test_reader.py::TestUrlValidation::test_adversarial_schemes_are_rejected` |
| 2 | Userinfo smuggling (`https://example.com@169.254.169.254/`) | the real host is validated; metadata address rejected | `tests/test_reader.py::TestUrlValidation::test_userinfo_cannot_smuggle_a_metadata_address` |
| 3 | Redirect to cloud metadata (`169.254.169.254`) | redirect hop rejected, second request never issued | `tests/test_reader.py::TestSsrfAndRedirects::test_redirect_to_private_address_is_rejected` |
| 4 | Redirect to a non-HTTP scheme | rejected during hop validation | `tests/test_reader.py::TestSsrfAndRedirects::test_redirect_to_non_http_scheme_is_rejected` |
| 5 | Public hostname whose DNS resolves to a private address | rejected before the request | `tests/test_reader.py::TestSsrfAndRedirects::test_hostname_resolving_to_private_address_is_rejected` |
| 6 | IPv4-mapped IPv6 private address (`::ffff:127.0.0.1`) | classified as blocked | `tests/test_reader.py::TestSsrfAndRedirects::test_ipv4_mapped_ipv6_private_address_is_blocked` |
| 7 | Redirect loop | capped at `MAX_REDIRECTS`, raises `TooManyRedirects` | `tests/test_reader.py::TestSsrfAndRedirects::test_redirect_loop_is_capped` |
| 8 | TLS certificate failure | surfaced by default; fallback only with explicit opt-in and `tls_verified=false` | `tests/test_reader.py::TestSSLRetry` |
| 9 | Lookalike domain (`evil-anthropic.com`) | no trust boost by substring | `tests/test_sites_library.py::TestBoostResults::test_lookalike_domain_is_not_boosted` |
| 10 | Lookalike domain auto-learning (`notopenai.com`) | falls back to `dev_tools`, not the impersonated category | `tests/test_sites_library.py::TestAutoLearning::test_auto_add_lookalike_does_not_inherit_category` |
| 11 | Extraction quality mistaken for credibility | auto-learned domain never receives `boost=true` | `tests/test_sites_library.py::TestAutoLearning::test_auto_add_does_not_grant_trust_boost` |
| 12 | Cache cross-mode leakage (`preview` served from `full`) | distinct keys per `mode`, normalized URL | `tests/test_cache.py::TestCacheUrlNormalization` |

## Known gaps (not coverage)

- Hidden-instruction content (`<div hidden>ignore previous instructions…`) is not asserted at
  extraction time. Remote content is treated as data by policy; the suite proves it is fetched
  and parsed, not that a downstream model ignores it.
- DNS pinning is proven hermetically and by live smoke against public hosts, not against a
  malicious resolver.
- No decompression-bomb, PDF-hidden-layer or EXIF case yet; they belong to the reader/OCR
  phases (F10) and remain not measured.

Last reviewed: 2026-12-04 (F1c).
