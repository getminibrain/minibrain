import { type TrainingMethod, trainingMethodOf } from "./modelLinks";

export const METHOD_LABELS: Record<TrainingMethod, string> = {
    sft: "Supervised fine-tuning (SFT)",
    full: "Full fine-tuning",
    dpo: "Preference tuning (DPO)",
    grpo: "Reinforcement fine-tuning (GRPO)",
};

export const METHOD_SHORT: Record<TrainingMethod, string> = {
    sft: "SFT",
    full: "Full",
    dpo: "DPO",
    grpo: "GRPO",
};

export const METHOD_PURPOSE: Record<TrainingMethod, string> = {
    sft: "Learns to answer like your examples by training a small adapter on the base. The usual first step.",
    full: "Updates every weight of the base instead of an adapter. It can learn more from large datasets, needs several times the memory, and each version keeps a full copy of the weights.",
    dpo: "Learns from feedback where a reviewer preferred another answer: it moves towards the corrected answer and away from the model's own.",
    grpo: "Answers each prompt several times, scores every answer with the model's graders and learns from the better ones. Slow; best when the graders say what a good answer is.",
};

export const METHOD_META: Record<TrainingMethod, string> = {
    sft: "trains an adapter",
    full: "trains every weight",
    dpo: "learns from corrected answers",
    grpo: "rewards answers with the graders",
};

export function methodLabel(method: string | null | undefined): string {
    const found = trainingMethodOf(method);
    return found ? METHOD_LABELS[found] : METHOD_LABELS.sft;
}

export function methodShort(method: string | null | undefined): string {
    const found = trainingMethodOf(method);
    return found ? METHOD_SHORT[found] : METHOD_SHORT.sft;
}

export function adapterMethod(method: string | null | undefined): boolean {
    return trainingMethodOf(method) !== "full";
}
