import {
    IconChevronDown,
    IconListCheck,
    IconScript,
    IconStack2,
    IconThumbUp,
    IconTrophy,
} from "@tabler/icons-react";
import { Badge, RadioCard, RadioCards, cn } from "obp-ui";
import { type ReactNode, useEffect, useState } from "react";
import type { TrainMethod } from "~/lib/modelLinks";

const MORE = ["dpo", "full", "grpo"] as const;

type Training = "sft" | (typeof MORE)[number];

function isMore(method: TrainMethod): boolean {
    return (MORE as readonly string[]).includes(method);
}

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
    sft: "Fastest · least memory",
    full: "Several times the memory",
    dpo: "Needs 20 feedback pairs",
    grpo: "Needs graders · about 3× slower",
};

function Facts({ method, blocked }: { method: Training; blocked: string | null }) {
    return (
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            {method === "sft" ? (
                <Badge variant="info">Recommended</Badge>
            ) : (
                <Badge variant="neutral">Beta</Badge>
            )}
            {blocked ? (
                <span className="text-warning">{blocked}</span>
            ) : (
                <span className="text-muted-foreground tabular-nums">{FACTS[method]}</span>
            )}
        </span>
    );
}

function MethodCard({ method, blocked }: { method: Training; blocked: string | null }) {
    return (
        <RadioCard
            value={method}
            icon={ICONS[method]}
            title={TITLES[method]}
            description={SUMMARY[method]}
            disabled={Boolean(blocked)}
        >
            <Facts method={method} blocked={blocked} />
        </RadioCard>
    );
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
    const [more, setMore] = useState(isMore(value));
    useEffect(() => {
        if (isMore(value)) {
            setMore(true);
        }
    }, [value]);
    return (
        <div className="flex flex-col gap-3">
            <RadioCards
                value={value}
                onValueChange={(next) => onChange(next as TrainMethod)}
                aria-label="Method"
            >
                <MethodCard method="sft" blocked={blocked} />
                <RadioCard
                    value="instructions"
                    icon={<IconScript />}
                    title="Instructions only"
                    description="No training: changes the instructions on the base and is scored in a minute."
                />
                {more &&
                    MORE.map((method) => (
                        <MethodCard key={method} method={method} blocked={blocked} />
                    ))}
            </RadioCards>
            <button
                type="button"
                aria-expanded={more}
                onClick={() => setMore(!more)}
                disabled={more && isMore(value)}
                className="flex h-8 w-fit items-center gap-2 rounded-md px-1 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50"
            >
                {more
                    ? "Fewer methods"
                    : "More methods, in beta: preference (DPO), full fine-tuning, reinforcement (GRPO)"}
                <IconChevronDown
                    aria-hidden="true"
                    className={cn(
                        "size-4 shrink-0 transition-transform duration-100 motion-reduce:transition-none",
                        more && "rotate-180",
                    )}
                />
            </button>
        </div>
    );
}
