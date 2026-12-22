from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from datasets import Dataset
from peft import PeftModel
from transformers import PreTrainedModel, PreTrainedTokenizerBase, TrainerCallback
from trl.trainer.grpo_config import GRPOConfig
from trl.trainer.grpo_trainer import GRPOTrainer

from minibrain.base_models import BaseModelSpec
from minibrain.ml.arguments import lora_config, shared_arguments
from minibrain.ml.context import FinalError, JobSpec
from minibrain.ml.methods import GRPO_COMPLETION_TOKENS, GRPO_GENERATIONS, GRPO_TEMPERATURE
from minibrain.serve.controls import Controls
from minibrain.serve.dialects import answer_text
from minibrain.tasks.contracts import Contract
from minibrain.tasks.examples import Example, Message, Turn
from minibrain.tasks.graders import Grader, GraderError, Judge, build
from minibrain.tasks.judge import Item, grade_value, messages_for
from minibrain.tasks.prompting import Prompting

if TYPE_CHECKING:
    from minibrain.ml.runtime import Runtime

VERDICT_TOKENS = 64
JUDGE_BATCH = 8
Verdicts = Callable[[list[list[Message]]], list[str]]
Reward = Callable[..., list[float | None]]


def completion_text(completion: Any) -> str:
    if isinstance(completion, str):
        return completion
    if isinstance(completion, list) and completion and isinstance(completion[-1], dict):
        return str(completion[-1].get("content") or "")
    return ""


def examples_of(turns: Sequence[Any], expected: Sequence[str]) -> list[Example]:
    return [
        Example(tuple(Turn(str(turn["role"]), str(turn["content"])) for turn in conversation), str(answer))
        for conversation, answer in zip(turns, expected, strict=True)
    ]


class GraderReward:
    def __init__(self, grader: Grader, spec: BaseModelSpec) -> None:
        self.grader = grader
        self.metric = grader.metrics[0]
        self.spec = spec
        self.__name__ = grader.name

    def value(self, completion: Any, example: Example) -> float:
        answer = answer_text(self.spec, completion_text(completion))
        return float(self.grader.score(answer, example).get(self.metric, 0.0))

    def __call__(
        self, completions: Sequence[Any], expected: Sequence[str], turns: Sequence[Any], **_: Any
    ) -> list[float | None]:
        examples = examples_of(turns, expected)
        return [self.value(completion, example) for completion, example in zip(completions, examples, strict=True)]


class JudgeReward:
    def __init__(self, judge: Judge, spec: BaseModelSpec, verdicts: Verdicts) -> None:
        self.judge = judge
        self.spec = spec
        self.verdicts = verdicts
        self.__name__ = judge.name

    def conversation(self, completion: Any, example: Example) -> list[Message]:
        answer = answer_text(self.spec, completion_text(completion))
        item = Item("", example.input, example.expected, answer)
        return messages_for(self.judge.rubric, item, self.judge.instructions)

    def __call__(
        self, completions: Sequence[Any], expected: Sequence[str], turns: Sequence[Any], **_: Any
    ) -> list[float | None]:
        examples = examples_of(turns, expected)
        asked = [
            self.conversation(completion, example) for completion, example in zip(completions, examples, strict=True)
        ]
        found: list[float | None] = []
        for start in range(0, len(asked), JUDGE_BATCH):
            found += [grade_value(text) for text in self.verdicts(asked[start : start + JUDGE_BATCH])]
        return found


class JudgeModel:
    def __init__(self, spec: BaseModelSpec, device: str) -> None:
        self.spec = spec
        self.device = device
        self.runtime: Runtime | None = None

    def loaded(self) -> "Runtime":
        if self.runtime is None:
            from minibrain.ml.runtime import Runtime

            self.runtime = Runtime(self.spec, self.device)
        return self.runtime

    def __call__(self, conversations: list[list[Message]]) -> list[str]:
        runtime = self.loaded()
        prompts = [runtime.render(conversation) for conversation in conversations]
        return [answer_text(self.spec, item.text) for item in runtime.generate(prompts, None, VERDICT_TOKENS)]


def reward_of(grader: Grader, spec: BaseModelSpec, verdicts: Verdicts | None) -> Reward:
    if isinstance(grader, Judge):
        if verdicts is None:
            raise FinalError("The judge grader is a reward, but this run was given no judge model to load.")
        return JudgeReward(grader, spec, verdicts)
    return GraderReward(grader, spec)


def rewards_of(
    configs: Sequence[dict[str, Any]], contract: Contract, spec: BaseModelSpec, verdicts: Verdicts | None
) -> list[Reward]:
    if not configs:
        raise FinalError("Reinforcement fine-tuning needs at least one grader to reward answers with.")
    try:
        graders = [build(config, contract) for config in configs]
    except GraderError as error:
        raise FinalError(f"A grader cannot reward answers: {error}") from error
    return [reward_of(grader, spec, verdicts) for grader in graders]


def judge_verdicts(spec: JobSpec, device: str) -> Verdicts | None:
    found = spec.raw.get("judge_spec")
    return JudgeModel(BaseModelSpec.from_dict(found), device) if found else None


def prompt_row(prompting: Prompting, example: Example, controls: Controls) -> dict[str, Any]:
    return {
        "prompt": controls.value(prompting.messages(example.messages())),
        "expected": example.expected,
        "turns": example.messages(),
    }


def prompt_rows(prompting: Prompting, examples: list[Example], controls: Controls) -> Dataset:
    return Dataset.from_list([prompt_row(prompting, example, controls) for example in examples])


def grpo_batches(batch: int, accumulate: int, rows: int, generations: int) -> tuple[int, int]:
    limit = max(generations, rows * generations)
    if batch * accumulate <= limit and (batch * accumulate) % generations == 0:
        return batch, accumulate
    fitted = max(1, min(accumulate, limit // batch))
    while fitted > 1 and (batch * fitted) % generations:
        fitted -= 1
    if batch * fitted <= limit and (batch * fitted) % generations == 0:
        return batch, fitted
    return generations, 1


def grpo_config(checkpoints: Path, recipe: dict[str, Any], device: str, rows: int, spec: JobSpec) -> GRPOConfig:
    generations = int(recipe.get("generations") or GRPO_GENERATIONS)
    arguments = shared_arguments(checkpoints, recipe, device, rows * generations)
    batch, accumulate = grpo_batches(
        int(arguments["per_device_train_batch_size"]), int(arguments["gradient_accumulation_steps"]), rows, generations
    )
    arguments |= {
        "per_device_train_batch_size": batch,
        "gradient_accumulation_steps": accumulate,
        "num_generations": generations,
        "max_completion_length": int(recipe.get("completion_tokens") or GRPO_COMPLETION_TOKENS),
        "temperature": GRPO_TEMPERATURE,
        "chat_template_kwargs": dict(spec.base.template_kwargs),
        "per_device_eval_batch_size": max(int(arguments["per_device_eval_batch_size"]), generations),
    }
    return GRPOConfig(**arguments)


def grpo_trainer(
    model: PreTrainedModel | PeftModel,
    tokenizer: PreTrainedTokenizerBase,
    rows: Dataset,
    rewards: list[Reward],
    config: GRPOConfig,
    recipe: dict[str, Any],
    callbacks: list[TrainerCallback],
) -> GRPOTrainer:
    continued = isinstance(model, PeftModel)
    return GRPOTrainer(
        model=model,
        reward_funcs=list(rewards),
        args=config,
        train_dataset=rows,
        processing_class=tokenizer,
        peft_config=None if continued else lora_config(recipe, model),
        callbacks=callbacks,
    )
