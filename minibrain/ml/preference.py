from pathlib import Path
from typing import Any

from datasets import Dataset
from peft import PeftModel
from transformers import PreTrainedModel, PreTrainedTokenizerBase, TrainerCallback
from trl.trainer.dpo_config import DPOConfig
from trl.trainer.dpo_trainer import DPOTrainer

from minibrain.data.preferences import Pair
from minibrain.ml.arguments import lora_config, shared_arguments
from minibrain.ml.context import FinalError, JobSpec
from minibrain.ml.examples import Encoded, encode_all
from minibrain.ml.methods import DPO_BETA, MIN_PAIRS
from minibrain.tasks.examples import ASSISTANT, Example
from minibrain.tasks.prompting import Prompting

REFERENCE = "ref"


def stored_pairs(spec: JobSpec, max_rows: int) -> list[Pair]:
    pairs = [Pair.from_dict(item) for item in spec.raw.get("pairs") or []][-max_rows:]
    if len(pairs) < MIN_PAIRS:
        raise FinalError(f"Preference tuning needs at least {MIN_PAIRS} preference pairs; this run has {len(pairs)}.")
    return pairs


def pair_row(spec: JobSpec, prompting: Prompting, pair: Pair) -> dict[str, Any]:
    row: dict[str, Any] = {
        "prompt": prompting.messages(pair.example.messages()),
        "chosen": [{"role": ASSISTANT, "content": pair.chosen}],
        "rejected": [{"role": ASSISTANT, "content": pair.rejected}],
    }
    if spec.base.template_kwargs:
        row["chat_template_kwargs"] = dict(spec.base.template_kwargs)
    return row


def pair_rows(spec: JobSpec, prompting: Prompting, pairs: list[Pair]) -> Dataset:
    return Dataset.from_list([pair_row(spec, prompting, pair) for pair in pairs])


def longer(first: Encoded, second: Encoded) -> Encoded:
    return first if len(first.tokens) >= len(second.tokens) else second


def encoded_pairs(
    tokenizer: PreTrainedTokenizerBase, prompting: Prompting, pairs: list[Pair], template_kwargs: dict[str, Any]
) -> list[Encoded]:
    chosen = encode_all(tokenizer, prompting, [pair.example for pair in pairs], template_kwargs)
    rejected = encode_all(
        tokenizer, prompting, [Example(pair.example.turns, pair.rejected) for pair in pairs], template_kwargs
    )
    return [longer(first, second) for first, second in zip(chosen, rejected, strict=True)]


def dpo_config(checkpoints: Path, recipe: dict[str, Any], device: str, rows: int) -> DPOConfig:
    arguments = shared_arguments(checkpoints, recipe, device, rows)
    arguments |= {"max_length": int(recipe["seq_len"]), "beta": float(recipe.get("beta", DPO_BETA))}
    return DPOConfig(**arguments)


def dpo_trainer(
    model: PreTrainedModel | PeftModel,
    tokenizer: PreTrainedTokenizerBase,
    rows: Dataset,
    config: DPOConfig,
    recipe: dict[str, Any],
    callbacks: list[TrainerCallback],
) -> DPOTrainer:
    continued = isinstance(model, PeftModel)
    return DPOTrainer(
        model=model,
        args=config,
        train_dataset=rows,
        processing_class=tokenizer,
        peft_config=None if continued else lora_config(recipe, model),
        callbacks=callbacks,
    )


def without_reference(model: Any) -> None:
    configs = getattr(model, "peft_config", None)
    if isinstance(model, PeftModel) and isinstance(configs, dict) and REFERENCE in configs:
        model.set_adapter("default")
        model.delete_adapter(REFERENCE)
