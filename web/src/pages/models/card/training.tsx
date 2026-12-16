import { IconCpu } from "@tabler/icons-react";
import { Link } from "obp-ui";
import type { ReactNode } from "react";
import { Facts } from "~/components/Facts";
import { PanelSection } from "~/components/Section";
import { count, percent } from "~/lib/format";
import { modelPageHref } from "~/lib/modelLinks";
import { SCHEDULERS } from "../detail/train/recipe";
import { type ModelCard, NONE, Numeric, runFacts } from "./parts";

function warmupText(value: number | null | undefined): string {
    if (value === null || value === undefined) {
        return NONE;
    }
    return value === 0 ? "Off" : `${percent(value)} of steps`;
}

type GeneralMix = NonNullable<ModelCard["training"]["general_mix"]>;

function mixFact(mix: GeneralMix | null | undefined): [string, ReactNode][] {
    if (!mix) {
        return [];
    }
    const share =
        mix.share === null || mix.share === undefined ? "" : ` · ${percent(mix.share)} share`;
    return [
        [
            "General mix",
            <span
                key="mix"
                title={`SHA-256 ${mix.sha256} · ${mix.source ?? ""} · ${mix.licence ?? ""}`}
            >
                <Numeric value={`${count(mix.rows)} rows of ${mix.name} v${mix.version}${share}`} />
            </span>,
        ],
    ];
}

function scheduleText(value: string | null | undefined): string {
    return value ? (SCHEDULERS.find((item) => item.value === value)?.label ?? value) : NONE;
}

export function TrainingSection({ card }: { card: ModelCard }) {
    const training = card.training;
    const recipe = training.recipe;
    const origin = training.duplicated_from;
    const copied: [string, ReactNode][] = origin
        ? [
              [
                  "Duplicated from",
                  <Link
                      key="origin"
                      href={modelPageHref(origin.slug, "versions")}
                      className="text-primary hover:underline"
                  >
                      {`${origin.name} v${origin.number}`}
                  </Link>,
              ],
          ]
        : [];
    if (training.method === "prompt" || !recipe) {
        return (
            <PanelSection
                anchor="training"
                icon={IconCpu}
                title="Training"
                description="How the version was built."
            >
                <p>
                    {`Prompt-only: no weights were trained. The base model answers with the task prompt, the label list and ${training.few_shot_examples ?? 0} few-shot examples from the training split.`}
                </p>
                {origin && <Facts items={copied} />}
            </PanelSection>
        );
    }
    const value = (item: number | null | undefined) => <Numeric value={item ?? NONE} />;
    return (
        <PanelSection
            anchor="training"
            icon={IconCpu}
            title="Training"
            description="How the version was built."
        >
            <Facts
                items={[
                    ...copied,
                    ["Method", training.method_label ?? "Supervised fine-tuning (SFT)"],
                    ["Weights", training.weights === "full" ? "Full weights" : "LoRA adapter"],
                    ...(training.continued_from !== null && training.continued_from !== undefined
                        ? [["Continued from", `v${training.continued_from}`] as [string, string]]
                        : []),
                    ...(training.preference_pairs !== null &&
                    training.preference_pairs !== undefined
                        ? [
                              ["Preference pairs", value(training.preference_pairs)] as [
                                  string,
                                  ReactNode,
                              ],
                          ]
                        : []),
                    ...((training.rewards ?? []).length > 0
                        ? [["Rewards", (training.rewards ?? []).join(", ")] as [string, string]]
                        : []),
                    ["Strategy", recipe.strategy ?? NONE],
                    ["Rows trained on", value(training.examples)],
                    ...mixFact(training.general_mix),
                    ["Epochs", value(recipe.epochs)],
                    [
                        "LoRA rank and alpha",
                        <Numeric
                            key="lora"
                            value={`${recipe.rank ?? NONE} and ${recipe.alpha ?? NONE}`}
                        />,
                    ],
                    ["LoRA dropout", value(recipe.dropout)],
                    ["Learning rate", value(recipe.learning_rate)],
                    ["Warmup", warmupText(recipe.warmup)],
                    ["Schedule", scheduleText(recipe.scheduler)],
                    ["Weight decay", value(recipe.weight_decay)],
                    ["Sequence length", value(recipe.seq_len)],
                    [
                        "Batch size",
                        <Numeric
                            key="batch"
                            value={`${recipe.micro_batch ?? NONE} × ${recipe.grad_accum ?? NONE} accumulation`}
                        />,
                    ],
                    ["Final training loss", value(training.train_loss)],
                    ...runFacts(training.run),
                ]}
            />
        </PanelSection>
    );
}
