from searchlight.processing.ranking import canonical_url, rerank_results, rrf_fuse
from searchlight.search.base import SearchResult


def result(url: str, rank: int, title: str = "result") -> SearchResult:
    return SearchResult(title=title, url=url, snippet="a sufficiently long snippet", source="test", rank=rank)


def test_canonical_url_removes_fragment_and_trailing_slash():
    assert canonical_url("HTTPS://Example.com/docs/#intro") == "https://example.com/docs"


def test_canonical_url_drops_only_default_ports():
    assert canonical_url("http://Example.com:80/docs") == "http://example.com/docs"
    assert canonical_url("https://Example.com:443/docs") == "https://example.com/docs"
    assert canonical_url("https://Example.com:8443/docs") == "https://example.com:8443/docs"


def test_rrf_fuse_rewards_cross_engine_consensus():
    first = [result("https://example.com/a", 1), result("https://example.com/b", 2)]
    second = [result("https://example.com/b", 1), result("https://example.com/a", 2)]
    fused = rrf_fuse([first, second], limit=2)
    assert {item.url for item in fused} == {"https://example.com/a", "https://example.com/b"}
    assert fused[0].rank == 1


def test_rrf_fuse_is_deterministic_for_ties():
    first = [result("https://b.example", 1), result("https://a.example", 2)]
    second = [result("https://a.example", 1), result("https://b.example", 2)]
    assert [r.url for r in rrf_fuse([first, second])] == ["https://a.example", "https://b.example"]


def test_rerank_prefers_query_match_in_title():
    results = [
        result("https://example.com/generic", 1, "Generic guide"),
        result("https://example.com/target", 2, "Python asyncio tutorial"),
    ]
    results[0].snippet = "Unrelated material"
    results[1].snippet = "Learn Python asyncio"
    ranked = rerank_results("Python asyncio", results)
    assert ranked[0].url.endswith("/target")
    assert ranked[0].rank == 1
