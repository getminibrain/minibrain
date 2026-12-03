from pathlib import Path
from typing import Any

from datasets import Dataset, IterableDataset
from peft import PeftModel
from transformers import PreTrainedModel, PreTrainedTokenizerBase, ProcessorMixin, TrainerCallback
from trl.trainer.dpo_config import DPOConfig
from trl.trainer.dpo_trainer import DPOTrainer

from minibrain.data.preferences import Pair
from minibrain.ml.arguments import lora_config, shared_arguments
from minibrain.ml.context import FinalError, JobSpec
from minibrain.ml.examples import Encoded, encode_all, encode_turn
from minibrain.ml.methods import DPO_BETA, MIN_PAIRS
from minibrain.tasks.examples import ASSISTANT, Example
from minibrain.tasks.prompting import Prompting

REFERENCE = "ref"


def stored_pairs(spec: JobSpec, max_rows: int) -> list[Pair]:
    pairs = [Pair.from_dict(item) for item in spec.raw.get("pairs") or []][-max_rows:]
    if len(pairs) < MIN_PAIRS:
        raise FinalError(f"Preference tuning needs at least {MIN_PAIRS} preference pairs; this run has {len(pairs)}.")
    return pairs


def answer_of(tokenizer: Any, prompt: list[dict[str, Any]], answer: str, kwargs: dict[str, Any]) -> Encoded:
    return encode_turn(tokenizer, prompt, {"role": ASSISTANT, "content": answer}, kwargs)


def pair_row(tokenizer: Any, prompting: Prompting, pair: Pair, kwargs: dict[str, Any]) -> dict[str, list[int]]:
    prompt = prompting.messages(pair.example.messages())
    chosen = answer_of(tokenizer, prompt, pair.chosen, kwargs)
    rejected = answer_of(tokenizer, prompt, pair.rejected, kwargs)
    context = chosen.tokens[: chosen.offset]
    return {"prompt_ids": context, "chosen_ids": chosen.completion, "rejected_ids": rejected.completion}


def pair_rows(tokenizer: Any, prompting: Prompting, pairs: list[Pair], kwargs: dict[str, Any]) -> Dataset:
    return Dataset.from_list([pair_row(tokenizer, prompting, pair, kwargs) for pair in pairs])


class EncodedPairsTrainer(DPOTrainer):
    def _prepare_dataset(
        self,
        dataset: Dataset | IterableDataset,
        processing_class: PreTrainedTokenizerBase | ProcessorMixin,
        args: DPOConfig,
        dataset_name: str,
    ) -> Dataset | IterableDataset:
        limit = args.max_length
        if limit is None or args.truncation_mode != "keep_start":
            return dataset
        return dataset.filter(lambda row: len(row["prompt_ids"]) < limit)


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
    return EncodedPairsTrainer(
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
