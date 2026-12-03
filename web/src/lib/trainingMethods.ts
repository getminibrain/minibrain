import { type TrainingMethod, trainingMethodOf } from "./modelLinks";

const METHOD_LABELS: Record<TrainingMethod, string> = {
    sft: "Supervised fine-tuning (SFT)",
    full: "Full fine-tuning",
    dpo: "Preference tuning (DPO)",
    grpo: "Reinforcement fine-tuning (GRPO)",
};

const METHOD_SHORT: Record<TrainingMethod, string> = {
    sft: "SFT",
    full: "Full",
    dpo: "DPO",
    grpo: "GRPO",
};

export function methodLabel(method: string | null | undefined): string {
    const found = trainingMethodOf(method);
    return found ? METHOD_LABELS[found] : METHOD_LABELS.sft;
}

export function methodShort(method: string | null | undefined): string {
    const found = trainingMethodOf(method);
    return found ? METHOD_SHORT[found] : METHOD_SHORT.sft;
}
