"""
Assistant profiles.

Profiles are application policy, not domain policy. They describe deployment
choices such as feature availability and prompting style while keeping the
core use cases framework-free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


BASE_RAG_SYSTEM_PROMPT = """You are a precise and helpful assistant.
Answer the user's question based ONLY on the provided context.
If the context does not contain enough information to answer, say so clearly.
Do not hallucinate facts not present in the context."""


STRUCTURED_ANSWERING_INSTRUCTIONS = """When answering, use this structure:
Answer: a concise direct answer.
Evidence: cite the retrieved context in plain language.
Limitations: state any important gaps in the available context."""


@dataclass(frozen=True)
class ProfileFeatureFlags:
    streaming: bool
    feedback: bool
    online_eval: bool
    structured_answering: bool


@dataclass(frozen=True)
class AssistantProfile:
    name: str
    description: str
    system_prompt: str
    features: ProfileFeatureFlags
    prompt_overrides: dict[str, str] = field(default_factory=dict)

    def render_system_prompt(self, use_case: str = "answer") -> str:
        base_prompt = self.prompt_overrides.get(use_case, self.system_prompt)
        if not self.features.structured_answering:
            return base_prompt
        return f"{base_prompt}\n\n{STRUCTURED_ANSWERING_INSTRUCTIONS}"


class ProfileFeatureDisabledError(Exception):
    def __init__(self, profile_name: str, feature: str) -> None:
        self.profile_name = profile_name
        self.feature = feature
        super().__init__(
            f"Feature '{feature}' is not available for assistant profile '{profile_name}'."
        )


class ProfilePolicy:
    def __init__(self, profile: AssistantProfile) -> None:
        self._profile = profile

    def is_enabled(self, feature: str) -> bool:
        if not hasattr(self._profile.features, feature):
            raise ValueError(f"Unknown profile feature: {feature}")
        return bool(getattr(self._profile.features, feature))

    def require_enabled(self, feature: str) -> None:
        if not self.is_enabled(feature):
            raise ProfileFeatureDisabledError(self._profile.name, feature)


class PromptRenderer:
    def __init__(self, profile: AssistantProfile) -> None:
        self._profile = profile

    def system_prompt(self, use_case: str = "answer") -> str:
        return self._profile.render_system_prompt(use_case=use_case)

    def trace_metadata(self) -> dict[str, Any]:
        return {
            "assistant_profile": self._profile.name,
            "structured_answering": self._profile.features.structured_answering,
            "streaming_enabled": self._profile.features.streaming,
            "feedback_enabled": self._profile.features.feedback,
            "online_eval_enabled": self._profile.features.online_eval,
        }


class ProfileRegistry:
    def __init__(self, profiles: list[AssistantProfile]) -> None:
        if not profiles:
            raise ValueError("At least one assistant profile must be registered.")

        by_name: dict[str, AssistantProfile] = {}
        for profile in profiles:
            if profile.name in by_name:
                raise ValueError(f"Duplicate assistant profile: {profile.name}")
            by_name[profile.name] = profile
        self._profiles = MappingProxyType(by_name)

    def get(self, name: str) -> AssistantProfile:
        try:
            return self._profiles[name]
        except KeyError as exc:
            valid = ", ".join(sorted(self._profiles))
            raise ValueError(
                f"Unknown assistant profile: {name}. Valid profiles: {valid}."
            ) from exc

    def names(self) -> list[str]:
        return sorted(self._profiles)


def default_profile_registry() -> ProfileRegistry:
    return ProfileRegistry(
        profiles=[
            AssistantProfile(
                name="knowledge_assistant",
                description="General-purpose knowledge assistant for grounded RAG answers.",
                system_prompt=BASE_RAG_SYSTEM_PROMPT,
                features=ProfileFeatureFlags(
                    streaming=True,
                    feedback=True,
                    online_eval=True,
                    structured_answering=False,
                ),
            ),
            AssistantProfile(
                name="support_assistant",
                description="Support-focused assistant with structured answers.",
                system_prompt=(
                    "You are a precise and helpful support assistant.\n"
                    "Answer the user's question based ONLY on the provided context.\n"
                    "If the context does not contain enough information to answer, say so clearly.\n"
                    "Do not hallucinate facts not present in the context."
                ),
                features=ProfileFeatureFlags(
                    streaming=False,
                    feedback=True,
                    online_eval=False,
                    structured_answering=True,
                ),
                prompt_overrides={
                    "answer": (
                        "You are a precise and helpful support assistant.\n"
                        "Answer the user's support question based ONLY on the provided context.\n"
                        "If the context is missing required product or account details, say so clearly.\n"
                        "Do not hallucinate facts not present in the context."
                    )
                },
            ),
        ]
    )
