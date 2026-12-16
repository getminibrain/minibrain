from minibrain.providers.chat import ANTHROPIC, BEDROCK, GOOGLE, OPENAI, PROVIDER_LABELS

RESTRICTED = (OPENAI, ANTHROPIC, GOOGLE)
BEDROCK_VENDOR = "anthropic"
WARNING = (
    "{owner}'s terms forbid using its outputs to train other models, and accounts can be suspended for it. Use an "
    "open-weight reference model, such as gpt-oss-120b, Qwen or DeepSeek, to label rows for training."
)


def bedrock_vendor(model: str) -> str | None:
    parts = model.lower().split(".")
    return BEDROCK_VENDOR if BEDROCK_VENDOR in parts[:2] else None


def terms_owner(provider: str, model: str) -> str | None:
    if provider in RESTRICTED:
        return PROVIDER_LABELS[provider]
    if provider == BEDROCK and bedrock_vendor(model) is not None:
        return PROVIDER_LABELS[ANTHROPIC]
    return None


def restricts_training(provider: str, model: str) -> bool:
    return terms_owner(provider, model) is not None


def terms_warning(provider: str, model: str) -> str | None:
    owner = terms_owner(provider, model)
    return WARNING.format(owner=owner) if owner is not None else None
