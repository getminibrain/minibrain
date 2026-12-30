import math
from typing import Any

import torch
from transformers import TrainerCallback, TrainerControl, TrainerState, TrainingArguments
from trl.trainer.sft_trainer import SFTTrainer

from minibrain.ml.context import emit

SAFE_RATIO = 1 / 16
BACK_OFF = 4
SKIPS_IN_A_ROW = 5
IGNORED = -100


class LossScale(TrainerCallback):
    def __init__(self) -> None:
        self.ratio = SAFE_RATIO
        self.value = 1.0
        self.skipped = 0

    def follow(self, labelled: float) -> None:
        self.value = 2.0 ** math.floor(math.log2(max(labelled * self.ratio, 1.0)))

    def enlarge(self, gradient: torch.Tensor) -> torch.Tensor:
        return gradient * self.value

    def restore(self, gradient: torch.Tensor) -> torch.Tensor:
        return gradient / self.value

    def watch(self, model: Any) -> None:
        for parameter in model.parameters():
            if parameter.requires_grad:
                parameter.register_hook(self.restore)

    def on_pre_optimizer_step(
        self, args: TrainingArguments, state: TrainerState, control: TrainerControl, **kwargs: Any
    ) -> None:
        trained = [parameter for parameter in kwargs["model"].parameters() if parameter.grad is not None]
        if all(bool(torch.isfinite(parameter.grad).all()) for parameter in trained):
            self.skipped = 0
            return
        self.skipped += 1
        if self.skipped >= SKIPS_IN_A_ROW:
            raise FloatingPointError(f"the gradients overflowed in 16-bit {self.skipped} steps in a row")
        self.ratio /= BACK_OFF
        for parameter in trained:
            parameter.grad = None
        step = state.global_step + 1
        emit("train.step_skipped", f"Skipped step {step}: its gradients overflowed in 16-bit", "warning", step=step)


class HalfTrainer(SFTTrainer):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.loss_scale = LossScale()
        self.loss_scale.watch(self.model)
        self.add_callback(self.loss_scale)

    def compute_loss(
        self, model: Any, inputs: dict[str, Any], return_outputs: bool = False, num_items_in_batch: Any = None
    ) -> Any:
        found = super().compute_loss(model, inputs, return_outputs, num_items_in_batch)
        loss = found[0] if return_outputs else found
        if loss.requires_grad:
            labelled = (inputs["labels"] != IGNORED).sum() if num_items_in_batch is None else num_items_in_batch
            self.loss_scale.follow(float(labelled))
            loss.register_hook(self.loss_scale.enlarge)
        return found
