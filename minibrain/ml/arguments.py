from pathlib import Path
from typing import Any

import torch
from peft import LoraConfig

from minibrain.ml.devices import half_dtype, kind_of
from minibrain.ml.planner import DEFAULT_SEED, EVAL_SHARE, scheduler_type, train_steps, warmup_steps
from minibrain.ml.ranks import in_ranks
from minibrain.ml.strategies import lora_settings, trainer_settings

CHECKPOINT_STEPS = 50
ALL_LINEAR = "all-linear"
TEXT_MODEL = "language_model"
OUTSIDE_TEXT_MODEL = rf"(?!(?:.*\.)?{TEXT_MODEL}\.).*"


def micro_batches(recipe: dict[str, Any], device: str) -> tuple[int, int]:
    batch, accumulate = int(recipe["micro_batch"]), int(recipe["grad_accum"])
    return (1, batch * accumulate) if kind_of(device) == "mps" else (batch, accumulate)


def eval_steps(recipe: dict[str, Any], evaluate: bool) -> float | int | None:
    if not evaluate:
        return None
    every = recipe.get("eval_every")
    return int(every) if every else EVAL_SHARE


def shared_arguments(
    checkpoints: Path, recipe: dict[str, Any], device: str, rows: int, evaluate: bool = False
) -> dict[str, Any]:
    batch, accumulate = micro_batches(recipe, device)
    settings = trainer_settings(recipe)
    devices = int(recipe.get("devices") or 1)
    steps = train_steps(rows, settings.epochs, settings.micro_batch * devices, settings.grad_accum)
    warmup = warmup_steps(settings.warmup, steps)
    found = {
        "output_dir": str(checkpoints),
        "num_train_epochs": settings.epochs,
        "per_device_train_batch_size": batch,
        "gradient_accumulation_steps": accumulate,
        "learning_rate": settings.learning_rate,
        "gradient_checkpointing": settings.checkpointing,
        "gradient_checkpointing_kwargs": {"use_reentrant": False} if settings.checkpointing else None,
        "optim": settings.optimizer,
        "lr_scheduler_type": scheduler_type(settings.scheduler, warmup),
        "warmup_steps": warmup,
        "weight_decay": settings.weight_decay,
        "logging_steps": 1,
        "eval_strategy": "steps" if evaluate else "no",
        "eval_steps": eval_steps(recipe, evaluate),
        "per_device_eval_batch_size": batch,
        "save_strategy": "steps",
        "save_steps": CHECKPOINT_STEPS,
        "save_total_limit": 1,
        "report_to": "none",
        "disable_tqdm": True,
        "dataloader_pin_memory": False,
        "use_cpu": device == "cpu",
        "bf16": half_dtype(device) == torch.bfloat16,
        "fp16": half_dtype(device) == torch.float16,
        "seed": int(recipe.get("seed", DEFAULT_SEED)),
    }
    return found | sharding(settings.checkpointing) if in_ranks() else found


def sharding(checkpointing: bool) -> dict[str, Any]:
    return {
        "gradient_checkpointing": False,
        "gradient_checkpointing_kwargs": None,
        "fsdp": True,
        "fsdp_config": {
            "version": 2,
            "auto_wrap_policy": "TRANSFORMER_BASED_WRAP",
            "cpu_ram_efficient_loading": True,
            "state_dict_type": "FULL_STATE_DICT",
            "activation_checkpointing": checkpointing,
        },
    }


def lora_targets(model: torch.nn.Module) -> tuple[str | list[str], str | None]:
    names = {
        name.rsplit(".", 1)[-1]
        for name, module in model.named_modules()
        if isinstance(module, torch.nn.Linear) and TEXT_MODEL in name.split(".")[:-1]
    }
    return (sorted(names), OUTSIDE_TEXT_MODEL) if names else (ALL_LINEAR, None)


def lora_config(recipe: dict[str, Any], model: torch.nn.Module) -> LoraConfig:
    settings = lora_settings(recipe)
    targets, excluded = lora_targets(model)
    return LoraConfig(
        r=settings.rank,
        lora_alpha=settings.alpha,
        lora_dropout=settings.dropout,
        target_modules=targets,
        exclude_modules=excluded,
        task_type="CAUSAL_LM",
    )
