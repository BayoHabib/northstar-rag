"""Unit tests for runtime_metrics module."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from api.runtime_metrics import (
    _histogram_quantile,
    _list_all_traces,
    _summarize_trace_costs,
    prometheus_runtime_snapshot,
)


# ========== Fixtures ==========

@pytest.fixture
def mock_trace():
    """Create a mock trace with typical structure."""
    return SimpleNamespace(
        context=SimpleNamespace(chunks=[
            SimpleNamespace(source_id="doc-1"),
            SimpleNamespace(source_id="doc-2"),
        ]),
        prompt_tokens=SimpleNamespace(value=100),
        completion_tokens=SimpleNamespace(value=50),
    )


@pytest.fixture
def mock_trace_no_tokens():
    """Trace with context but missing token counts."""
    return SimpleNamespace(
        context=SimpleNamespace(chunks=[
            SimpleNamespace(source_id="doc-1"),
        ]),
        prompt_tokens=None,
        completion_tokens=None,
    )


@pytest.fixture
def mock_trace_no_context():
    """Trace with tokens but no context chunks."""
    return SimpleNamespace(
        context=SimpleNamespace(chunks=[]),
        prompt_tokens=SimpleNamespace(value=100),
        completion_tokens=SimpleNamespace(value=50),
    )


# ========== Tests for _list_all_traces ==========

class TestListAllTraces:
    @pytest.mark.asyncio
    async def test_list_all_traces_single_batch(self):
        """Test when all traces fit in a single batch."""
        traces = [
            SimpleNamespace(id="trace-1"),
            SimpleNamespace(id="trace-2"),
        ]
        store = SimpleNamespace(
            list_traces=AsyncMock(return_value=traces)
        )

        result = await _list_all_traces(store, batch_size=10)

        assert result == traces
        store.list_traces.assert_awaited_once_with(limit=10, offset=0)

    @pytest.mark.asyncio
    async def test_list_all_traces_multiple_batches(self):
        """Test pagination across multiple batches."""
        batch1 = [SimpleNamespace(id=f"trace-{i}") for i in range(1, 6)]
        batch2 = [SimpleNamespace(id=f"trace-{i}") for i in range(6, 11)]
        batch3 = [SimpleNamespace(id=f"trace-{i}") for i in range(11, 13)]  # Only 2 items (< batch_size)

        store = SimpleNamespace(
            list_traces=AsyncMock(side_effect=[batch1, batch2, batch3])
        )

        result = await _list_all_traces(store, batch_size=5)

        assert len(result) == 12
        assert result[0].id == "trace-1"
        assert result[-1].id == "trace-12"
        assert store.list_traces.await_count == 3  # Stops when batch < batch_size

    @pytest.mark.asyncio
    async def test_list_all_traces_empty_store(self):
        """Test when store has no traces."""
        store = SimpleNamespace(list_traces=AsyncMock(return_value=[]))

        result = await _list_all_traces(store, batch_size=10)

        assert result == []

    @pytest.mark.asyncio
    async def test_list_all_traces_partial_final_batch(self):
        """Test when final batch is smaller than batch_size."""
        batch1 = [SimpleNamespace(id=f"trace-{i}") for i in range(1, 6)]
        batch2 = [SimpleNamespace(id=f"trace-{i}") for i in range(6, 9)]  # 3 items

        store = SimpleNamespace(
            list_traces=AsyncMock(side_effect=[batch1, batch2])
        )

        result = await _list_all_traces(store, batch_size=5)

        assert len(result) == 8
        store.list_traces.assert_any_await(limit=5, offset=0)
        store.list_traces.assert_any_await(limit=5, offset=5)


# ========== Tests for _summarize_trace_costs ==========

class TestSummarizeTraceCosts:
    def test_summarize_single_trace_with_tokens(self, mock_trace):
        """Test cost calculation for single trace with tokens."""
        traces = [mock_trace]
        
        total_cost, traces_with_tokens, traces_with_context, total_sources = _summarize_trace_costs(
            traces,
            prompt_rate=0.0015,  # $1.50 per 1M tokens
            completion_rate=0.002,  # $2.00 per 1M tokens
        )

        assert traces_with_tokens == 1
        assert traces_with_context == 1
        assert total_sources == 2
        assert total_cost > 0  # Should have calculated a cost

    def test_summarize_mixed_traces(self, mock_trace, mock_trace_no_tokens, mock_trace_no_context):
        """Test cost calculation with mixed trace types."""
        traces = [mock_trace, mock_trace_no_tokens, mock_trace_no_context]
        
        total_cost, traces_with_tokens, traces_with_context, total_sources = _summarize_trace_costs(
            traces,
            prompt_rate=0.0015,
            completion_rate=0.002,
        )

        assert traces_with_tokens == 2  # mock_trace and mock_trace_no_context
        assert traces_with_context == 2  # mock_trace and mock_trace_no_tokens
        assert total_sources == 3

    def test_summarize_no_traces(self):
        """Test summarization with empty traces list."""
        total_cost, traces_with_tokens, traces_with_context, total_sources = _summarize_trace_costs(
            [],
            prompt_rate=0.0015,
            completion_rate=0.002,
        )

        assert total_cost == 0.0
        assert traces_with_tokens == 0
        assert traces_with_context == 0
        assert total_sources == 0

    def test_summarize_trace_with_null_tokens(self):
        """Test trace where tokens are explicitly None."""
        trace = SimpleNamespace(
            context=SimpleNamespace(chunks=[]),
            prompt_tokens=None,
            completion_tokens=None,
        )
        
        total_cost, traces_with_tokens, traces_with_context, total_sources = _summarize_trace_costs(
            [trace],
            prompt_rate=0.0015,
            completion_rate=0.002,
        )

        assert traces_with_tokens == 0
        assert total_cost == 0.0

    def test_summarize_trace_with_partial_tokens(self):
        """Test trace where only one token type is available."""
        trace = SimpleNamespace(
            context=SimpleNamespace(chunks=[]),
            prompt_tokens=SimpleNamespace(value=100),
            completion_tokens=None,
        )
        
        total_cost, traces_with_tokens, _, _ = _summarize_trace_costs(
            [trace],
            prompt_rate=0.0015,
            completion_rate=0.002,
        )

        assert traces_with_tokens == 0
        assert total_cost == 0.0


# ========== Tests for _histogram_quantile ==========

class TestHistogramQuantile:
    def test_quantile_empty_buckets(self):
        """Test quantile calculation with no buckets."""
        result = _histogram_quantile(0.95, {})
        assert result == 0.0

    def test_quantile_zero_total_count(self):
        """Test quantile with all buckets having zero count."""
        buckets = {10.0: 0.0, 50.0: 0.0, 100.0: 0.0}
        result = _histogram_quantile(0.95, buckets)
        assert result == 0.0

    def test_quantile_simple_buckets(self):
        """Test quantile interpolation with simple buckets."""
        # Cumulative buckets: 0-10ms: 10 requests, 10-50ms: 30 requests, 50-100ms: 50 requests
        buckets = {10.0: 10.0, 50.0: 30.0, 100.0: 50.0}
        
        result = _histogram_quantile(0.95, buckets)
        
        # 95th percentile of 50 total: target is 47.5
        # Falls in the 50.0 bucket range (30-50 cumulative)
        assert result > 50.0

    def test_quantile_with_infinite_bucket(self):
        """Test quantile when target falls in infinity bucket."""
        buckets = {10.0: 5.0, 50.0: 8.0, float("inf"): 10.0}
        
        result = _histogram_quantile(0.99, buckets)
        
        # 99th percentile (9.9) falls in the infinity bucket
        # Should return prev_upper (50.0)
        assert result == 50.0

    def test_quantile_p50_median(self):
        """Test 50th percentile (median) calculation."""
        buckets = {10.0: 10.0, 50.0: 20.0, 100.0: 30.0}
        
        result = _histogram_quantile(0.5, buckets)
        
        # 50th percentile of 30 total: target is 15
        # Falls in the 50.0 bucket (10-20 cumulative)
        assert 10.0 < result < 50.0

    def test_quantile_single_bucket(self):
        """Test quantile with single bucket."""
        buckets = {100.0: 100.0}
        
        result = _histogram_quantile(0.95, buckets)
        
        # p95 of 100 = 95, falls in the single bucket
        # Interpolation: 0 + (100 - 0) * (95/100) = 95.0
        assert result == 95.0

    def test_quantile_returns_prev_upper_when_bucket_count_non_positive(self):
        """Exercise bucket_count <= 0 defensive branch."""
        buckets = {10.0: 5.0, 50.0: 5.0, 100.0: 10.0}

        result = _histogram_quantile(0.5, buckets)

        assert result == 10.0

    def test_quantile_returns_last_upper_when_target_not_found(self):
        """Exercise fallback return after loop for out-of-range quantile."""
        buckets = {10.0: 1.0, 20.0: 2.0, 30.0: 3.0}

        result = _histogram_quantile(1.5, buckets)

        assert result == 30.0


# ========== Tests for prometheus_runtime_snapshot ==========

class TestPrometheusRuntimeSnapshot:
    def test_empty_registry(self):
        """Test snapshot with no metrics in registry."""
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[])
            
            result = prometheus_runtime_snapshot()
            
            assert result["request_count"] == 0.0
            assert result["error_rate"] == 0.0
            assert result["latency_p95_ms"] == 0.0

    def test_http_requests_total_metric(self):
        """Test collection of http_requests_total metric."""
        sample1 = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/api/qa", "status": "200"},
            value=100.0,
        )
        sample2 = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/api/qa", "status": "500"},
            value=5.0,
        )
        metric = SimpleNamespace(
            name="http_requests_total",
            samples=[sample1, sample2],
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])
            
            result = prometheus_runtime_snapshot()
            
            assert result["request_count"] == 105.0
            assert result["error_rate"] == 5.0 / 105.0

    def test_http_requests_excluded_handlers(self):
        """Test that metrics endpoint requests are excluded."""
        sample1 = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/api/qa", "status": "200"},
            value=100.0,
        )
        sample2 = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/metrics/prometheus", "status": "200"},
            value=50.0,
        )
        metric = SimpleNamespace(
            name="http_requests_total",
            samples=[sample1, sample2],
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])
            
            result = prometheus_runtime_snapshot()
            
            # Only sample1 (100) should be counted, sample2 excluded
            assert result["request_count"] == 100.0

    def test_http_request_duration_buckets(self):
        """Test collection of duration buckets."""
        duration_samples = [
            SimpleNamespace(
                name="http_request_duration_seconds_bucket",
                labels={"handler": "/api/qa", "le": "0.1"},
                value=50.0,
            ),
            SimpleNamespace(
                name="http_request_duration_seconds_bucket",
                labels={"handler": "/api/qa", "le": "0.5"},
                value=80.0,
            ),
            SimpleNamespace(
                name="http_request_duration_seconds_bucket",
                labels={"handler": "/api/qa", "le": "+Inf"},
                value=100.0,
            ),
        ]
        metric = SimpleNamespace(
            name="http_request_duration_seconds",
            samples=duration_samples,
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])
            
            result = prometheus_runtime_snapshot()
            
            # Should have calculated p95 latency
            assert "latency_p95_ms" in result
            assert result["latency_p95_ms"] >= 0

    def test_http_requests_total_skips_non_matching_sample_name(self):
        """Exercise sample-name filter for request totals."""
        sample = SimpleNamespace(
            name="http_requests_created",
            labels={"handler": "/api/qa", "status": "200"},
            value=123.0,
        )
        metric = SimpleNamespace(name="http_requests_total", samples=[sample])

        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])

            result = prometheus_runtime_snapshot()

            assert result["request_count"] == 0.0

    def test_duration_buckets_skip_excluded_handler(self):
        """Exercise excluded handler branch for duration histogram."""
        sample = SimpleNamespace(
            name="http_request_duration_seconds_bucket",
            labels={"handler": "/metrics", "le": "0.5"},
            value=50.0,
        )
        metric = SimpleNamespace(name="http_request_duration_seconds", samples=[sample])

        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])

            result = prometheus_runtime_snapshot()

            assert result["latency_p95_ms"] == 0.0

    def test_duration_buckets_skip_missing_le_label(self):
        """Exercise missing-le branch for duration histogram."""
        sample = SimpleNamespace(
            name="http_request_duration_seconds_bucket",
            labels={"handler": "/api/qa"},
            value=50.0,
        )
        metric = SimpleNamespace(name="http_request_duration_seconds", samples=[sample])

        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])

            result = prometheus_runtime_snapshot()

            assert result["latency_p95_ms"] == 0.0

    def test_http_metric_with_missing_labels(self):
        """Test handling of metrics with missing labels."""
        samples = [
            SimpleNamespace(
                name="http_requests_total",
                labels={"handler": "/api/qa"},  # missing 'status'
                value=100.0,
            ),
            SimpleNamespace(
                name="http_requests_total",
                labels={"status": "200"},  # has status, handler defaults to empty string
                value=50.0,
            ),
        ]
        metric = SimpleNamespace(
            name="http_requests_total",
            samples=samples,
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])
            
            result = prometheus_runtime_snapshot()
            
            # First sample skipped (no status), second sample counted (has status)
            assert result["request_count"] == 50.0

    def test_http_metric_invalid_status_code(self):
        """Test handling of non-numeric status codes."""
        sample = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/api/qa", "status": "invalid"},
            value=100.0,
        )
        metric = SimpleNamespace(
            name="http_requests_total",
            samples=[sample],
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[metric])
            
            result = prometheus_runtime_snapshot()
            
            # Invalid status should be skipped
            assert result["request_count"] == 0.0

    def test_prometheus_snapshot_with_all_metrics(self):
        """Test comprehensive snapshot with all metric types."""
        request_sample = SimpleNamespace(
            name="http_requests_total",
            labels={"handler": "/api/qa", "status": "200"},
            value=100.0,
        )
        duration_sample = SimpleNamespace(
            name="http_request_duration_seconds_bucket",
            labels={"handler": "/api/qa", "le": "1.0"},
            value=100.0,
        )
        request_metric = SimpleNamespace(
            name="http_requests_total",
            samples=[request_sample],
        )
        duration_metric = SimpleNamespace(
            name="http_request_duration_seconds",
            samples=[duration_sample],
        )
        
        with patch("api.runtime_metrics.REGISTRY") as mock_registry:
            mock_registry.collect = MagicMock(return_value=[request_metric, duration_metric])
            
            result = prometheus_runtime_snapshot()
            
            assert result["request_count"] == 100.0
            assert result["error_rate"] == 0.0
            assert "latency_p95_ms" in result
