from pathlib import Path

import torch
from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
from transformers import GenerationConfig, PreTrainedTokenizerFast, Qwen2Config, Qwen2ForCausalLM

from minibrain.base_models import BaseModelSpec

END = "<|im_end|>"
PAD = "<|endoftext|>"
START = "<|im_start|>"
CHAT_TEMPLATE = (
    "{% for message in messages %}"
    "<|im_start|>{{ message['role'] }}\n{{ message['content'] }}<|im_end|>\n"
    "{% endfor %}"
    "{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}"
)
CORPUS = [
    "system user assistant",
    "Sort the ticket: my card was charged twice",
    "billing bug refund",
    "the app crashes when I open settings",
    "please send my money back",
    "Classify the ticket into billing, bug or refund.",
]


def tiny_tokenizer() -> PreTrainedTokenizerFast:
    tokenizer = Tokenizer(models.BPE())
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=320,
        special_tokens=[PAD, START, END],
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    tokenizer.train_from_iterator(CORPUS, trainer)
    wrapped = PreTrainedTokenizerFast(tokenizer_object=tokenizer, eos_token=END, pad_token=PAD)
    wrapped.chat_template = CHAT_TEMPLATE
    return wrapped


def token_id(tokenizer: PreTrainedTokenizerFast, token: str) -> int:
    found = tokenizer.convert_tokens_to_ids(token)
    if not isinstance(found, int):
        raise TypeError(f"{token} is not one token")
    return found


def tiny_model(folder: Path, dtype: torch.dtype | None = None) -> BaseModelSpec:
    tokenizer = tiny_tokenizer()
    config = Qwen2Config(
        vocab_size=len(tokenizer),
        hidden_size=32,
        intermediate_size=64,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        max_position_embeddings=512,
        tie_word_embeddings=True,
        eos_token_id=token_id(tokenizer, END),
        pad_token_id=token_id(tokenizer, PAD),
    )
    model = Qwen2ForCausalLM(config)
    model.generation_config = GenerationConfig(
        eos_token_id=config.eos_token_id, pad_token_id=config.pad_token_id, do_sample=False
    )
    folder.mkdir(parents=True, exist_ok=True)
    if dtype is not None:
        torch.nn.Module.to(model, dtype)
    model.save_pretrained(str(folder))
    tokenizer.save_pretrained(str(folder))
    return BaseModelSpec(
        key="tiny-qwen",
        repo="tiny/qwen",
        revision="",
        license="Apache-2.0",
        path=str(folder),
        stop_tokens=(END, PAD),
    )


def tiny_shape() -> dict[str, int | bool]:
    return {
        "hidden": 32,
        "layers": 2,
        "vocab": 320,
        "heads": 4,
        "kv_heads": 2,
        "head_dim": 8,
        "intermediate": 64,
        "tied": True,
    }
