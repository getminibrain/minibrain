import math
import os
import shutil
import signal
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, NoReturn, Protocol

import torch
from datasets import Dataset
from peft import PeftModel
from transformers import (
    AutoConfig,
    PreTrainedModel,
    PreTrainedTokenizerBase,
    PrinterCallback,
    TrainerCallback,
    TrainerControl,
    TrainerState,
    TrainingArguments,
)
from trl.trainer.sft_config import SFTConfig
from trl.trainer.sft_trainer import SFTTrainer

from minibrain.base_models import BaseModelSpec
from minibrain.data.preferences import Pair
from minibrain.data.splits import read_split
from minibrain.ml.arguments import lora_config, shared_arguments
from minibrain.ml.checkpoints import PAUSED, SAVED, resume_point, step_of
from minibrain.ml.context import PAUSED_EXIT, FinalError, JobSpec, emit, run_child, write_result
from minibrain.ml.devices import cap_to_grant, forced_training_device, kind_of, rank_device, training_device
from minibrain.ml.examples import Encoded, encode_all, encode_turn
from minibrain.ml.half import HalfTrainer
from minibrain.ml.metal import narrow_vocabulary_tiles, take_metal_turn
from minibrain.ml.methods import DPO, FULL, GRPO, SFT, label_of, method_of
from minibrain.ml.planner import DEFAULT_SEED, EVAL_ROWS
from minibrain.ml.preference import dpo_config, dpo_trainer, encoded_pairs, pair_rows, stored_pairs, without_reference
from minibrain.ml.ranks import Ranks, exit_as, in_ranks, leads, world_size
from minibrain.ml.rewards import grpo_config, grpo_trainer, judge_verdicts, prompt_rows, rewards_of
from minibrain.ml.runtime import load_tokenizer
from minibrain.ml.strategies import fitted_recipe, halved, load_training_model, peak_memory, trainer_settings
from minibrain.recipes import DEFAULT_RECIPE
from minibrain.serve.controls import tokenizer_controls
from minibrain.supervise import python_module
from minibrain.tasks.examples import Example
from minibrain.tasks.general_mix import MixMismatchError, chat_of, recorded_mix, shuffled_rows
from minibrain.tasks.prompting import Prompting

HALF_DTYPES = frozenset({torch.bfloat16, torch.float16})
DEVICE_MARK = "training-device"
CHECKPOINT_SECONDS = 600.0
FIRST_STEP_SECONDS = 900.0
STALL_SECONDS = 180.0
STALL_FACTOR = 10.0
WATCH_SECONDS = 5.0
DIVERGED = "Training diverged: some trained weights are no longer numbers. Lower the learning rate and train again."


class Trainer(Protocol):
    def train(self, resume_from_checkpoint: str | None) -> Any: ...


def rounded(value: Any, digits: int = 6) -> float | None:
    return round(float(value), digits) if isinstance(value, int | float) and math.isfinite(value) else None


class MetricsCallback(TrainerCallback):
    def __init__(self, memory: Callable[[], int | None], clock: Callable[[], float] = time.monotonic) -> None:
        self.memory = memory
        self.clock = clock
        self.began = 0.0
        self.first_step = 0
        self.last: tuple[float, float] | None = None

    def on_train_begin(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.began = self.clock()
        self.first_step = state.global_step
        self.last = None

    def throughput(self, moment: float, tokens: Any) -> float | None:
        if not isinstance(tokens, int | float):
            return None
        last, self.last = self.last, (moment, float(tokens))
        start, seen = last if last is not None else (self.began, 0.0)
        return round((tokens - seen) / (moment - start), 1) if moment > start and tokens >= seen else None

    def eta(self, moment: float, step: int, total: int) -> float | None:
        done = step - self.first_step
        return round((moment - self.began) / done * (total - step), 1) if done > 0 else None

    def on_log(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **kwargs: Any) -> None:
        logs: dict[str, Any] = kwargs.get("logs") or {}
        step, total = state.global_step, state.max_steps or 1
        if "eval_loss" in logs:
            loss = float(logs["eval_loss"])
            emit("train.eval", f"Held-out loss {loss:.4f} at step {step}", step=step, eval_loss=rounded(loss))
        if "loss" not in logs:
            return
        moment = self.clock()
        loss = float(logs["loss"])
        emit(
            "train.step",
            f"Step {step} of {total}: loss {loss:.4f}",
            progress=step / total,
            step=step,
            steps=total,
            epoch=rounded(state.epoch, 4),
            loss=rounded(loss),
            learning_rate=rounded(logs.get("learning_rate"), 10),
            grad_norm=rounded(logs.get("grad_norm")),
            token_accuracy=rounded(logs.get("mean_token_accuracy")),
            reward=rounded(logs.get("reward")),
            tokens_per_second=self.throughput(moment, logs.get("num_tokens")),
            memory_bytes=self.memory(),
            eta_seconds=self.eta(moment, step, total),
            elapsed_seconds=round(moment - self.began, 1),
        )


class CheckpointClock(TrainerCallback):
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.last = 0.0

    def on_train_begin(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.last = self.clock()

    def on_step_end(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        if self.clock() - self.last >= CHECKPOINT_SECONDS:
            control.should_save = True

    def on_save(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.last = self.clock()
        step = state.global_step
        emit(SAVED, f"Saved a checkpoint at step {step}", step=step)


class PauseWatch(TrainerCallback):
    def __init__(self) -> None:
        self.asked = threading.Event()
        self.training = False
        self.mark: Path | None = None
        self.stopped_at: int | None = None

    def ask(self, *_: Any) -> None:
        self.asked.set()
        if not self.training:
            self.forget_device()
            sys.exit(PAUSED_EXIT)

    def forget_device(self) -> None:
        if self.mark is not None:
            self.mark.unlink(missing_ok=True)

    def on_train_begin(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.training = True

    def on_step_end(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        if agreed(self.asked.is_set()) and state.global_step < state.max_steps:
            control.should_save = True
            control.should_training_stop = True
            self.stopped_at = state.global_step

    def stop(self, step: int) -> NoReturn:
        self.forget_device()
        emit(PAUSED, f"Paused at step {step}; its checkpoint is kept", step=step)
        sys.stdout.flush()
        sys.exit(PAUSED_EXIT)


def agreed(asked: bool) -> bool:
    if not in_ranks() or not torch.distributed.is_initialized():
        return asked
    flag = torch.tensor([int(asked)], device=torch.cuda.current_device())
    torch.distributed.all_reduce(flag, op=torch.distributed.ReduceOp.MAX)
    return bool(flag.item())


class StallWatch(TrainerCallback):
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.since: float | None = None
        self.longest: float | None = None

    def on_train_begin(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.since = self.clock()

    def on_step_end(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        moment = self.clock()
        if self.since is not None:
            self.longest = max(self.longest or 0.0, moment - self.since)
        self.since = moment

    def on_prediction_step(
        self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any
    ) -> None:
        self.since = self.clock()

    def on_evaluate(self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **_: Any) -> None:
        self.since = self.clock()

    def limit(self) -> float:
        return FIRST_STEP_SECONDS if self.longest is None else max(STALL_SECONDS, STALL_FACTOR * self.longest)

    def stalled(self) -> bool:
        return self.since is not None and self.clock() - self.since > self.limit()


def watch(stall: StallWatch, on_stall: Callable[[str], None], stop: threading.Event) -> None:
    while not stop.wait(WATCH_SECONDS):
        if stall.stalled():
            on_stall(f"no training step finished on the Metal GPU in {stall.limit():.0f} s")
            return


def restart_on_cpu(reason: str) -> NoReturn:
    emit("train.device_fallback", f"{reason}; training again on the CPU", "warning", device="cpu", reason=reason)
    sys.stdout.flush()
    os.execv(sys.executable, python_module("minibrain.ml.train", *sys.argv[1:]))


def chosen_device(mark: Path, checkpoints: Path) -> str:
    device = training_device()
    if kind_of(device) != "mps" or forced_training_device():
        return device
    tried = mark.read_text().strip() if mark.exists() else None
    if tried is None:
        mark.write_text("mps")
        return device
    if tried == "mps":
        shutil.rmtree(checkpoints, ignore_errors=True)
        mark.write_text("cpu")
    return "cpu"


@dataclass(frozen=True)
class Run:
    trainer: Any
    rows: int
    held_out: int
    general: int = 0


@dataclass(frozen=True)
class Inputs:
    spec: JobSpec
    method: str
    prompting: Prompting
    tokenizer: PreTrainedTokenizerBase
    examples: list[Example]
    pairs: list[Pair]


def training_examples(spec: JobSpec, max_rows: int | None) -> list[Example]:
    return read_split(spec.path("dataset_version"), "train")[:max_rows]


def training_rows(inputs: Inputs, examples: list[Example], limit: int | None = None) -> Dataset:
    encoded = encode_all(inputs.tokenizer, inputs.prompting, examples, inputs.spec.base.template_kwargs)
    kept = [item for item in encoded if limit is None or item.offset < limit]
    return Dataset.from_list([item.row() for item in kept])


def general_encoded(inputs: Inputs, recipe: dict[str, Any], limit: int) -> list[Encoded]:
    try:
        mix = recorded_mix(recipe)
    except MixMismatchError as error:
        raise FinalError(str(error)) from error
    if mix is None:
        return []
    wanted = int(mix["rows"])
    found: list[Encoded] = []
    for row in shuffled_rows(int(recipe.get("seed", DEFAULT_SEED))):
        prompt, answer = chat_of(row)
        encoded = encode_turn(inputs.tokenizer, prompt, answer, inputs.spec.base.template_kwargs)
        if len(encoded.tokens) <= limit:
            found.append(encoded)
        if len(found) == wanted:
            break
    return found


def mixed_rows(task: Dataset, general: list[Encoded]) -> Dataset:
    if not general:
        return task
    return Dataset.from_list([*task.to_list(), *(item.row() for item in general)])


def held_out_rows(inputs: Inputs, limit: int | None = None) -> Dataset | None:
    examples = read_split(inputs.spec.path("dataset_version"), "eval")[:EVAL_ROWS]
    rows = training_rows(inputs, examples, limit) if examples else None
    return rows if rows is not None and len(rows) else None


def sft_config(checkpoints: Path, recipe: dict[str, Any], device: str, rows: int, evaluate: bool = False) -> SFTConfig:
    arguments = shared_arguments(checkpoints, recipe, device, rows, evaluate)
    arguments |= {
        "max_length": trainer_settings(recipe).max_length,
        "prediction_loss_only": True,
        "completion_only_loss": True,
    }
    return SFTConfig(**arguments)


def starting_model(spec: JobSpec, device: str, recipe: dict[str, Any]) -> PreTrainedModel | PeftModel:
    model = load_training_model(spec.base, device, recipe)
    start = spec.optional_path("start_adapter")
    if start is None:
        return model
    return PeftModel.from_pretrained(model, str(start), is_trainable=True)


def callbacks_for(device: str, stall: "StallWatch | None", pause: PauseWatch) -> list[TrainerCallback]:
    return [MetricsCallback(lambda: peak_memory(device)), CheckpointClock(), pause, *([stall] if stall else [])]


def supervised_run(
    inputs: Inputs, recipe: dict[str, Any], device: str, checkpoints: Path, callbacks: list[TrainerCallback]
) -> Run:
    limit = trainer_settings(recipe).max_length
    rows = training_rows(inputs, inputs.examples, limit)
    if not len(rows):
        raise FinalError(
            f"Every example's prompt fills the {limit}-token sequence length, so none has an answer to learn."
        )
    general = general_encoded(inputs, recipe, limit)
    rows = mixed_rows(rows, general)
    held_out = held_out_rows(inputs, limit)
    model = load_training_model(inputs.spec.base, device, recipe, full=inputs.method == FULL)
    trainer = (HalfTrainer if halved(recipe, device) else SFTTrainer)(
        model=model,
        args=sft_config(checkpoints, recipe, device, len(rows), evaluate=held_out is not None),
        train_dataset=rows,
        eval_dataset=held_out,
        processing_class=inputs.tokenizer,
        peft_config=None if inputs.method == FULL else lora_config(recipe, model),
        callbacks=callbacks,
    )
    return Run(trainer, len(rows), len(held_out) if held_out is not None else 0, len(general))


def preference_run(
    inputs: Inputs, recipe: dict[str, Any], device: str, checkpoints: Path, callbacks: list[TrainerCallback]
) -> Run:
    rows = pair_rows(inputs.tokenizer, inputs.prompting, inputs.pairs, inputs.spec.base.template_kwargs)
    config = dpo_config(checkpoints, recipe, device, len(rows))
    model = starting_model(inputs.spec, device, recipe)
    return Run(dpo_trainer(model, inputs.tokenizer, rows, config, recipe, callbacks), len(rows), 0)


def reward_run(
    inputs: Inputs, recipe: dict[str, Any], device: str, checkpoints: Path, callbacks: list[TrainerCallback]
) -> Run:
    spec = inputs.spec
    graders = spec.raw.get("graders") or []
    rewards = rewards_of(graders, inputs.prompting.contract, spec.base, judge_verdicts(spec, device))
    rows = prompt_rows(inputs.prompting, inputs.examples, tokenizer_controls(inputs.tokenizer))
    config = grpo_config(checkpoints, recipe, device, len(rows), spec)
    model = starting_model(spec, device, recipe)
    return Run(grpo_trainer(model, inputs.tokenizer, rows, rewards, config, recipe, callbacks), len(rows), 0)


RUNS = {SFT: supervised_run, FULL: supervised_run, DPO: preference_run, GRPO: reward_run}


def planned_rows(inputs: Inputs) -> list[Encoded]:
    template = inputs.spec.base.template_kwargs
    if inputs.method == DPO:
        return encoded_pairs(inputs.tokenizer, inputs.prompting, inputs.pairs, template)
    return encode_all(inputs.tokenizer, inputs.prompting, inputs.examples, template)


def method_inputs(spec: JobSpec, method: str, recipe: dict[str, Any], prompting: Prompting) -> Inputs:
    padding = "left" if method == GRPO else "right"
    tokenizer = load_tokenizer(spec.base, padding_side=padding)
    max_rows = int(recipe["max_rows"])
    pairs = stored_pairs(spec, max_rows) if method == DPO else []
    examples = [] if method == DPO else training_examples(spec, max_rows)
    return Inputs(spec, method, prompting, tokenizer, examples, pairs)


def base_dtype(base: BaseModelSpec) -> torch.dtype | None:
    config = AutoConfig.from_pretrained(base.folder(), local_files_only=True)
    found = getattr(config, "dtype", None) or getattr(config, "torch_dtype", None)
    if isinstance(found, str):
        found = getattr(torch, found, None)
    return found if found in HALF_DTYPES else None


def diverged(model: torch.nn.Module) -> bool:
    trained = (parameter for parameter in model.parameters() if parameter.requires_grad)
    return not all(bool(torch.isfinite(parameter).all()) for parameter in trained)


def save_trained(trainer: Any, method: str, out: Path, dtype: torch.dtype | None = None) -> None:
    if method == FULL:
        if dtype is not None and not in_ranks() and trainer.model.dtype != dtype:
            trainer.model.to(dtype)
        trainer.save_model(str(out))
        if leads():
            trainer.processing_class.save_pretrained(str(out))
        return
    without_reference(trainer.model)
    trainer.save_model(str(out))


def trained_mix(recipe: dict[str, Any], rows: int) -> dict[str, Any]:
    mix = recipe.get("general_mix")
    return {"general_mix": dict(mix) | {"rows": rows}} if isinstance(mix, dict) else {}


def devices_of(trainer: Any, device: str) -> int:
    if in_ranks():
        return world_size()
    return int(trainer.args.n_gpu) if kind_of(device) in ("cuda", "xpu") else 1


def join_ranks(device: str) -> str:
    from accelerate import PartialState

    local = rank_device()
    if kind_of(device) != "cuda" or local is None:
        return device
    torch.cuda.set_device(local)
    PartialState()
    return f"cuda:{local}"


def sharded_run(devices: int) -> NoReturn:
    emit("train.ranks", f"Training on {devices} GPUs, sharded with FSDP (beta)", devices=devices)
    sys.stdout.flush()
    raise SystemExit(exit_as(Ranks("minibrain.ml.train", sys.argv[1:], devices).run()))


def train(trainer: Trainer, resume: str | None, stall: StallWatch | None) -> Any:
    if stall is None:
        return trainer.train(resume_from_checkpoint=resume)
    stop = threading.Event()
    threading.Thread(target=watch, args=(stall, restart_on_cpu, stop), daemon=True).start()
    try:
        return trainer.train(resume_from_checkpoint=resume)
    except Exception as error:
        restart_on_cpu(f"the Metal GPU failed: {type(error).__name__}: {error}")
    finally:
        stop.set()


def main(spec: JobSpec, pause: PauseWatch | None = None) -> None:
    pause = pause or PauseWatch()
    stored = DEFAULT_RECIPE | spec.raw["recipe"]
    method = method_of(stored)
    checkpoints = spec.path("checkpoints")
    pause.mark = checkpoints.with_name(DEVICE_MARK)
    device = chosen_device(pause.mark, checkpoints)
    device = join_ranks(device) if in_ranks() else device
    take_metal_turn(device)
    narrow_vocabulary_tiles(device)
    prompting = Prompting.from_dict(spec.raw["prompting"])
    inputs = method_inputs(spec, method, stored, prompting)
    recipe = fitted_recipe(spec, stored, planned_rows(inputs), device)
    devices = int(recipe.get("devices") or 1)
    if devices > 1 and not in_ranks():
        sharded_run(devices)
    cap_to_grant()
    stall = StallWatch() if kind_of(device) == "mps" and not forced_training_device() else None
    run = RUNS[method](inputs, recipe, device, checkpoints, callbacks_for(device, stall, pause))
    resume = resume_point(checkpoints)
    resumed_from = step_of(resume) if resume is not None else None
    start = f"Resuming training from step {resumed_from}" if resume is not None else "Training"
    mixed = f" ({run.general} from the general instruction mix)" if run.general else ""
    emit(
        "train.start",
        f"{start} on {run.rows} rows{mixed} on {device} with {label_of(method)}",
        device=device,
        examples=run.rows,
        held_out=run.held_out,
        recipe=recipe,
        resume=resume is not None,
        resumed_from=resumed_from,
        method=method,
        devices=devices_of(run.trainer, device),
        general_rows=run.general,
    )
    trainer = run.trainer
    trainer.remove_callback(PrinterCallback)
    output = train(trainer, str(resume) if resume is not None else None, stall)
    if pause.stopped_at is not None:
        pause.stop(pause.stopped_at)
    if not in_ranks() and diverged(trainer.model):
        shutil.rmtree(checkpoints, ignore_errors=True)
        raise FinalError(DIVERGED)
    save_trained(trainer, method, spec.path("adapter_out"), base_dtype(spec.base) if method == FULL else None)
    summary = (
        recipe
        | {
            "method": method,
            "device": device,
            "devices": devices_of(trainer, device),
            "examples": run.rows,
            "train_seconds": output.metrics.get("train_runtime"),
            "train_loss": output.metrics.get("train_loss"),
            "peak_bytes": peak_memory(device),
        }
        | trained_mix(recipe, run.general)
    )
    write_result(spec, {"summary": summary})
    loss = summary["train_loss"]
    took = f" in {summary['train_seconds']:.0f} s" if isinstance(summary["train_seconds"], int | float) else ""
    ended = f"Trained{took}, mean loss {loss:.4f}" if isinstance(loss, int | float) else f"Trained{took}"
    emit("train.done", ended, progress=1.0, **summary)


if __name__ == "__main__":
    pausing = PauseWatch()
    signal.signal(signal.SIGUSR1, pausing.ask)
    run_child(partial(main, pause=pausing))
