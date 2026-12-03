from peft import get_peft_model
from transformers import AutoModelForCausalLM, Gemma4Config, PreTrainedModel, Qwen2Config

from minibrain.ml.arguments import ALL_LINEAR, lora_config
from minibrain.ml.planner import Base
from minibrain.models.rules import shape_of

RECIPE = {"rank": 8, "alpha": 16}


def tiny_gemma4() -> Gemma4Config:
    return Gemma4Config(
        text_config={
            "vocab_size": 128,
            "hidden_size": 32,
            "intermediate_size": 64,
            "num_hidden_layers": 2,
            "num_attention_heads": 2,
            "num_key_value_heads": 1,
            "head_dim": 16,
            "global_head_dim": 16,
            "hidden_size_per_layer_input": 8,
            "vocab_size_per_layer_input": 128,
            "layer_types": ["sliding_attention", "full_attention"],
        },
        vision_config={"hidden_size": 32, "intermediate_size": 64, "num_hidden_layers": 1, "num_attention_heads": 2},
        audio_config={"hidden_size": 32, "num_hidden_layers": 1, "num_attention_heads": 2, "output_proj_dims": 32},
    )


def adapted(model: PreTrainedModel) -> list[str]:
    wrapped = get_peft_model(model, lora_config(RECIPE, model))
    return [name for name, _ in wrapped.named_modules() if name.endswith(".lora_A")]


def test_lora_on_a_multimodal_base_trains_only_its_language_model() -> None:
    model = AutoModelForCausalLM.from_config(tiny_gemma4())
    assert type(model).__name__ == "Gemma4ForConditionalGeneration"
    assert any(name.startswith("model.vision_tower.") for name, _ in model.named_modules())
    names = adapted(model)
    assert names and all(".language_model." in name for name in names)
    assert {"q_proj", "o_proj", "down_proj"} <= {name.split(".")[-2] for name in names}


def test_lora_on_a_text_model_still_targets_all_linear_layers() -> None:
    config = Qwen2Config(
        vocab_size=64, hidden_size=16, intermediate_size=32, num_hidden_layers=1, num_attention_heads=2
    )
    model = AutoModelForCausalLM.from_config(config)
    assert lora_config(RECIPE, model).target_modules == ALL_LINEAR
    assert len(adapted(model)) == 7


def test_a_base_loaded_with_its_encoders_is_planned_on_every_parameter() -> None:
    config = tiny_gemma4().to_dict() | {"model_type": "gemma4"}
    shape = shape_of(config)
    assert shape is not None and shape["encoders"] is True
    whole = Base.of("gemma 4", 8.0, None, 131072, shape)
    assert whole.params == 8.0e9
    text = Base.of("text", 8.0, None, 131072, {key: value for key, value in shape.items() if key != "encoders"})
    assert text.params < 1e6
