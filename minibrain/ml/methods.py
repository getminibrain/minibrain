SFT = "sft"
FULL = "full"
DPO = "dpo"
GRPO = "grpo"
METHODS = (SFT, FULL, DPO, GRPO)
ADAPTER_METHODS = (SFT, DPO, GRPO)
STARTS_FROM_VERSION = (DPO, GRPO)

LABELS = {
    SFT: "Supervised fine-tuning (SFT)",
    FULL: "Full fine-tuning",
    DPO: "Preference tuning (DPO)",
    GRPO: "Reinforcement fine-tuning (GRPO)",
}
SHORT_LABELS = {SFT: "SFT", FULL: "Full", DPO: "DPO", GRPO: "GRPO"}

LEARNING_RATES = {SFT: 2e-4, FULL: 1e-5, DPO: 5e-6, GRPO: 1e-5}
MIN_PAIRS = 20
DPO_BETA = 0.1
GRPO_GENERATIONS = 4
GENERATION_CHOICES = (2, 4, 8, 16)
GRPO_TEMPERATURE = 1.0
GRPO_COMPLETION_TOKENS = 256


def method_of(recipe: dict | None) -> str:
    found = (recipe or {}).get("method")
    return found if found in METHODS else SFT


def label_of(method: str | None) -> str:
    return LABELS.get(method or SFT, LABELS[SFT])


def needs_pairs(method: str) -> bool:
    return method == DPO


def full_weights(method: str) -> bool:
    return method == FULL
