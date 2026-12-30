# Findings

Measured results that shaped the design. The code that produced them is in git history (`spikes/banking77`, removed
on 2026-11-02).

## Banking77: prompting vs LoRA (2026-10-29, Apple M1 Pro 16 GB)

Classify, 77 banking intents ([PolyAI/banking77](https://huggingface.co/datasets/PolyAI/banking77), CC-BY-4.0) on
`Qwen/Qwen3-0.6B` with thinking disabled. Golden set 50 and eval 500 from the test split; 10 few-shot examples and
9,993 training rows from the train split (seed 7).

| Version | Golden accuracy | Eval accuracy | Eval macro F1 | Invalid | p50 | p95 | Prompt tokens |
|---|---|---|---|---|---|---|---|
| Prompt only: label list and 10 few-shot turns | 32.0% | 43.0% | 0.393 | 6.0% | 429 ms | 484 ms | 758 |
| LoRA (r 16, all linear layers), short prompt | 76.0% | 83.6% | 0.818 | 2.2% | 188 ms | 284 ms | 45 |

- Training: 5,000 rows, 1 epoch, effective batch 16, on CPU, 38.8 minutes.
- Latency: per request, unbatched, MPS inference in fp32.

- **Training beats prompting by a wide margin:** eval accuracy 43% → 84%, 2.3× lower median latency, 17× fewer prompt
  tokens because the label list is no longer needed.
- **Chat template parity:** with thinking disabled on both sides, the serving prompt ends with an empty think block and
  training continues it with `label<|im_end|>`.
- **Few-shot examples must not come from the golden set,** or the prompt-only version is scored on its own examples.
- **Invalid labels stay at 2.2% with free generation.** Constrained decoding (`response_format: json_schema` on
  SGLang) should take this to zero.
- **50 golden examples are noisy:** one row moves the score 2 points, and golden and eval differ by 8–11 points.
  Promotion uses the larger held-out split, not the golden set alone.
- **The Metal GPU hangs during LoRA backward** (M1 Pro, macOS 27.0.1, torch 2.15): `kIOGPUCommandBufferCallbackError`
  within 3–8 steps, with SDPA and eager attention. Inference on MPS is fine, and CPU training was only ~1.8× slower.
- **One example per micro-batch keeps the Metal GPU alive** (same M1 Pro, 2026-11-05): batch 4 hung in the first
  steps (`kIOGPUCommandBufferCallbackErrorHang`), while batch 1 with 4 accumulation steps trained 40 steps of
  Qwen3-0.6B LoRA (160 rows, rank 8) in 83 s, to the same loss as the CPU. minibrain trains on MPS that way, and a
  job that still fails or stalls there starts again on the CPU.

## The Metal GPU hang has one cause (2026-12-30, Apple M1 Pro 16 GB, macOS 27.0.1)

TRL's fused loss works through the vocabulary in tiles of 32,768 columns. In the backward pass each full tile is
multiplied by the matching slice of the output layer, and Apple's matrix library hangs on an inner size of exactly
32,768. This explains the hangs of 5 November above; the batch size only changed how often they came.

| What ran (fresh process each time) | Hung |
|---|---|
| The one multiplication, 255 or more positions by 32,768 columns | 10 of 10 |
| The same by 8,192, 16,384, 24,576, 30,720 or 32,767 columns | 0 of 30 |
| Qwen3 0.6B LoRA, 512 tokens, TRL's tile of 32,768 | 5 of 5 |
| The same with a tile of 8,192 or 4,096, or no fused loss | 0 of 25 |
| minibrain's training job, 512 tokens, tile of 32,768 | 4 of 5 went back to the CPU |
| minibrain's training job, 512 tokens, tile of 8,192 | 0 of 5 |

- torch 2.10, 2.14, 2.15 and 2.16 all hang, and TRL 1.21 still uses 32,768, so no upgrade fixes it. On 2.10 and 2.14
  the hang raised no error and left wrong numbers.
- The rate falls with length: 1 of 5 processes hung at 63 positions and 2 of 5 at 111, in about 2,000 calls.
  Short demo rows mostly got through; long rows never did.
- Above 32,768 columns PyTorch uses its own, slower code (83 ms against 10 ms a call).
- Speed and gradients are the same at 8,192. Not tested: M2 to M4, and more than one row a step.
- Loading weights once deadlocked between two of transformers' loading threads inside safetensors 0.8.0, with no GPU
  work running, so minibrain turns those threads off on a Mac (`HF_DEACTIVATE_ASYNC_LOAD=1`).

## A 16-bit base for LoRA on the Apple GPU (2026-12-30, Apple M1 Pro 16 GB)

LoRA rank 16, one row a micro-batch, tile of 8,192. Memory is the Metal driver's, in GiB; the load peak comes before
training starts.

| Model, tokens a row | fp32 training | fp16 training | fp32 load | fp16 load |
|---|---|---|---|---|
| Qwen3 0.6B, 2,048 | 4.8 | 3.6 | 4.6 | 2.9 |
| Qwen3.5 2B, 512 | 8.2 | 4.3 | 11.4 | 7.5 |
| Qwen3.5 2B, 2,048 | 10.2 | 6.3 | 11.4 | 7.5 |

- **Quality matches.** On the card payments demo, final held-out loss is 0.0313 in fp32 and 0.0315 in fp16 (0.6B), and
  0.2329 and 0.2332 on 300 rows (2B). Answers there are 4 to 5 tokens; long answers were checked by their gradients only.
- **It is not faster.** 284 s against 291 s on 0.6B. On 2B it was up to 2.7 times faster only because fp32 swapped.
- **Gradients need a scale.** What counts is the scale divided by the labelled tokens in the step. A sixteenth keeps
  cosine 0.99999 to fp32 and stays 8 times below the worst overflow in 12 rows of 2B.
- **Without checkpointing, 2B uses more than its layer sizes suggest:** 8.5 GiB at 512 tokens and 10.4 at 768 in fp16,
  because its linear-attention layers store more. 0.6B used 7.2 at 1,024.
- Loading 2B in fp32 peaks 3% above its plan (11.4 against 11.1), inside the 15% headroom.
- Not measured: other model families, DPO, GRPO, M2 to M4.

## Training memory planner on Apple silicon (2026-11-05, Apple M1 Pro 16 GB)

`Qwen/Qwen3-0.6B` LoRA (r 16, all linear layers, dropout 0.05), 160 Banking77 rows, longest example 109 tokens, so a
112-token sequence length; effective batch 16, one epoch, torch 2.15, transformers 5.21, TRL 1.16. Measured peak is
the Metal driver's allocation on MPS and the process's peak resident memory on the CPU. GB are GiB, as on screen.

| Device | Precision | Checkpointing | Micro-batch | Planned peak | Measured peak | Time |
|---|---|---|---|---|---|---|
| MPS | fp32 | off | 1 | 3.7 GB | 3.4 GB | 92 s |
| MPS | fp32 | on | 1 | 3.1 GB | 2.8 GB | 228 s |
| CPU | fp32 | off | 8 | 9.6 GB | 4.8 GB | 156 s |

- **On MPS the plan is 8–11% above the measurement,** so the 85% headroom is not eaten by the estimate. The
  machine reports 11.8 GB of GPU-usable unified memory (`torch.mps.recommended_max_memory`).
- **Checkpointing saved 0.6 GB (16%) here but took 2.5× as long** at one row per micro-batch, so the planner turns it
  on only when the faster option does not fit.
- **On the CPU the plan is twice the measurement:** the activation and logit terms are conservative there. They are
  the same per-token terms as on CUDA, which no NVIDIA GPU has checked yet; QLoRA has not run either.
- Counting parameters from the shape matters for tied embeddings: Qwen3-0.6B's safetensors hold 0.75B values (the
  tied output layer is stored twice), but training holds 0.6B; weights from the file size were 0.6 GB too high.

## Hugging Face downloads: minibrain's stream against `hf_hub_download` (2026-12-05, Apple M1 Pro, home line)

The same files from huggingface.co, one after the other, nothing cached.

| File | Plain `httpx` stream | minibrain's download path (`install()`) | `hf_hub_download` (with `hf-xet` 1.7.1) |
|---|---|---|---|
| SmolLM2 360M `model.safetensors`, 690 MB | 91.5 MB/s | 91.0 MB/s | 79.9 MB/s |
| Qwen3 1.7B first shard, 3.2 GB | 88.7 MB/s | | 86.4 MB/s |

- **The 7 MB/s seen on 4 Dec did not come back:** minibrain's own path reached the line's speed, hashing included, so
  the code is not the bottleneck. That slowness came from the line or the Hub's CDN at the time, where Hugging Face's
  parallel transfers measured 20 to 60 MB/s.
- **Switching gains nothing on a fast line** and changes resume, progress and the model folder (`local_dir` leaves a
  `.cache/huggingface` folder in it). It pays only where a single connection is throttled; measure there first.

