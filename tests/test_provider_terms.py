import pytest

from minibrain.providers.terms import restricts_training, terms_warning


@pytest.mark.parametrize(
    ("provider", "model", "restricted"),
    [
        ("openai", "gpt-5", True),
        ("anthropic", "claude-opus-5-5", True),
        ("google", "gemini-3-pro", True),
        ("bedrock", "anthropic.claude-opus-5-5", True),
        ("bedrock", "us.anthropic.claude-sonnet-4-5-v1:0", True),
        ("bedrock", "openai.gpt-oss-120b-1:0", False),
        ("bedrock", "meta.llama4-maverick-17b-instruct-v1:0", False),
        ("openai_compatible", "gpt-oss-120b", False),
        ("openai_compatible", "claude-via-proxy", False),
    ],
)
def test_which_providers_terms_restrict_training_on_their_outputs(provider: str, model: str, restricted: bool) -> None:
    assert restricts_training(provider, model) is restricted
    assert (terms_warning(provider, model) is not None) is restricted


def test_the_warning_names_the_model_maker_and_open_weight_teachers() -> None:
    warning = terms_warning("bedrock", "global.anthropic.claude-opus-5-5")
    assert warning is not None
    assert warning.startswith("Anthropic's terms forbid using its outputs to train other models")
    assert "accounts can be suspended" in warning
    assert "gpt-oss-120b, Qwen or DeepSeek" in warning
