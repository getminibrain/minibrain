import {
    IconListCheck,
    IconScript,
    IconStack2,
    IconThumbUp,
    IconTrophy,
} from "@tabler/icons-react";
import { RadioCard, RadioCards } from "obp-ui";
import type { ReactNode } from "react";
import type { TrainMethod } from "~/lib/modelLinks";

const TRAINING = ["sft", "full", "dpo", "grpo"] as const;

type Training = (typeof TRAINING)[number];

const ICONS: Record<Training, ReactNode> = {
    sft: <IconListCheck />,
    full: <IconStack2 />,
    dpo: <IconThumbUp />,
    grpo: <IconTrophy />,
};

const TITLES: Record<Training, string> = {
    sft: "Supervised (SFT)",
    full: "Full fine-tuning",
    dpo: "Preference (DPO)",
    grpo: "Reinforcement (GRPO)",
};

const SUMMARY: Record<Training, string> = {
    sft: "Learns to answer like your examples, with a small adapter on the base.",
    full: "Updates every weight of the base. Learns more from large datasets.",
    dpo: "Learns from answers a reviewer corrected in feedback.",
    grpo: "Answers several times and learns from what your graders score best.",
};

const FACTS: Record<Training, string> = {
    sft: "The usual first step · fastest · least memory",
    full: "Several times the memory",
    dpo: "Needs 20 feedback pairs",
    grpo: "Needs graders · about 3× slower",
};

function Facts({ text, blocked }: { text: string; blocked: string | null }) {
    if (blocked) {
        return <span className="text-warning">{blocked}</span>;
    }
    return <span className="text-muted-foreground tabular-nums">{text}</span>;
}

export function MethodCards({
    value,
    onChange,
    blocked,
}: {
    value: TrainMethod;
    onChange: (method: TrainMethod) => void;
    blocked: string | null;
}) {
    return (
        <RadioCards
            value={value}
            onValueChange={(next) => onChange(next as TrainMethod)}
            aria-label="Method"
        >
            {TRAINING.map((method) => (
                <RadioCard
                    key={method}
                    value={method}
                    icon={ICONS[method]}
                    title={TITLES[method]}
                    description={SUMMARY[method]}
                    disabled={Boolean(blocked)}
                >
                    <Facts text={FACTS[method]} blocked={blocked} />
                </RadioCard>
            ))}
            <RadioCard
                value="instructions"
                icon={<IconScript />}
                title="Instructions only"
                description="No training: changes the instructions on the base and is scored in a minute."
                className="sm:col-span-2"
            />
        </RadioCards>
    );
}
