"""Unit tests for config and workflow registry."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.llm.mock import MockLLMClient
from app.workflows.registry import get_workflow, list_workflows, serialize_definition


def test_settings_defaults():
    """Settings should load with sensible defaults."""
    s = Settings()
    assert s.app_name == "agentic-workflow-system"
    assert s.api_v1_prefix == "/v1"
    assert s.workflow_max_concurrent >= 1


def test_settings_environment_variants():
    s_test = Settings(app_env="test")
    assert s_test.is_test is True
    assert s_test.is_development is False

    s_dev = Settings(app_env="development")
    assert s_dev.is_development is True


def test_registry_lists_workflows():
    names = list_workflows()
    assert "extract-classify" in names
    assert "summarize" in names


def test_get_workflow_returns_steps():
    llm = MockLLMClient(latency_ms=0)
    steps = get_workflow("extract-classify", llm)
    assert len(steps) == 3
    assert [s.name for s in steps] == ["extract", "transform", "classify"]


def test_get_workflow_unknown_name_raises():
    llm = MockLLMClient(latency_ms=0)
    with pytest.raises(KeyError, match="Unknown workflow"):
        get_workflow("does-not-exist", llm)


def test_serialize_definition_shape():
    llm = MockLLMClient(latency_ms=0)
    steps = get_workflow("extract-classify", llm)
    snapshot = serialize_definition(steps)
    assert "steps" in snapshot
    assert len(snapshot["steps"]) == 3
    for s in snapshot["steps"]:
        assert "name" in s
        assert "config" in s
