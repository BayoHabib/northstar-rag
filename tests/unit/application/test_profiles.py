import pytest

from application.profiles import (
    ProfileFeatureDisabledError,
    ProfilePolicy,
    PromptRenderer,
    STRUCTURED_ANSWERING_INSTRUCTIONS,
    default_profile_registry,
)


class TestDefaultProfileRegistry:
    def test_default_profiles_exist(self):
        registry = default_profile_registry()

        assert registry.names() == ["knowledge_assistant", "support_assistant"]

    def test_unknown_profile_raises_clear_error(self):
        registry = default_profile_registry()

        with pytest.raises(ValueError, match="Unknown assistant profile: missing"):
            registry.get("missing")

    def test_knowledge_assistant_feature_flags(self):
        profile = default_profile_registry().get("knowledge_assistant")

        assert profile.features.streaming is True
        assert profile.features.feedback is True
        assert profile.features.online_eval is True
        assert profile.features.structured_answering is False

    def test_support_assistant_feature_flags(self):
        profile = default_profile_registry().get("support_assistant")

        assert profile.features.streaming is False
        assert profile.features.feedback is True
        assert profile.features.online_eval is False
        assert profile.features.structured_answering is True

    def test_structured_prompt_added_only_when_enabled(self):
        knowledge = default_profile_registry().get("knowledge_assistant")
        support = default_profile_registry().get("support_assistant")

        assert STRUCTURED_ANSWERING_INSTRUCTIONS not in knowledge.render_system_prompt()
        assert STRUCTURED_ANSWERING_INSTRUCTIONS in support.render_system_prompt()

    def test_prompt_renderer_uses_per_use_case_override(self):
        support = default_profile_registry().get("support_assistant")
        renderer = PromptRenderer(support)

        prompt = renderer.system_prompt(use_case="answer")

        assert "support question" in prompt
        assert STRUCTURED_ANSWERING_INSTRUCTIONS in prompt

    def test_profile_policy_requires_enabled_feature(self):
        support = default_profile_registry().get("support_assistant")
        policy = ProfilePolicy(support)

        policy.require_enabled("feedback")
        with pytest.raises(ProfileFeatureDisabledError, match="streaming"):
            policy.require_enabled("streaming")

    def test_prompt_renderer_trace_metadata(self):
        knowledge = default_profile_registry().get("knowledge_assistant")
        renderer = PromptRenderer(knowledge)

        metadata = renderer.trace_metadata()

        assert metadata["assistant_profile"] == "knowledge_assistant"
        assert metadata["streaming_enabled"] is True
        assert metadata["online_eval_enabled"] is True
