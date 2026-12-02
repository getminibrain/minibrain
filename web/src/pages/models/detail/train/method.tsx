import type { VersionInfo } from "~/api/client";
import { FormControl, FormRow } from "~/components/FormRows";
import { PickSelect } from "~/components/PickSelect";
import { SkeletonText } from "~/components/Skeletons";
import { count } from "~/lib/format";
import { methodShort } from "~/lib/trainingMethods";
import { GENERATION_CHOICES } from "./recipe";
import type { TrainRun } from "./useTrainRun";

const BASE = "base";

const GRPO_WORK_PER_ANSWER = 3;

function FieldError({ text }: { text: string | undefined }) {
    return text ? <p className="text-sm text-destructive">{text}</p> : null;
}

function StartRow({ run, versions }: { run: TrainRun; versions: VersionInfo[] }) {
    const starts = run.info?.method_facts?.starts ?? [];
    const scores = new Map(versions.map((version) => [version.number, version.score]));
    return (
        <FormRow
            id="train-start"
            label="Start from"
            tip="The base, or a ready LoRA version to keep training. The new version is still one adapter on the base, and the deploy rule judges it like any other."
        >
            <FormControl>
                <PickSelect
                    id="train-start"
                    value={run.startVersion === null ? BASE : String(run.startVersion)}
                    onChange={(next) => run.setStartVersion(next === BASE ? null : Number(next))}
                    options={[
                        { value: BASE, label: "The base model", meta: "a new adapter" },
                        ...starts.map((item, index) => {
                            const score = scores.get(item.number);
                            return {
                                value: String(item.number),
                                label: `v${item.number} · ${methodShort(item.method)}`,
                                meta:
                                    typeof score === "number"
                                        ? `held-out ${(score * 100).toFixed(1)}%`
                                        : "not scored",
                                separated: index === 0,
                            };
                        }),
                    ]}
                />
            </FormControl>
        </FormRow>
    );
}

function PairsRow({ run, error }: { run: TrainRun; error: string | undefined }) {
    const facts = run.info?.method_facts;
    const pairs = facts?.pairs ?? null;
    const needed = facts?.min_pairs ?? 20;
    return (
        <FormRow
            id="train-pairs"
            label="Preference pairs"
            align="start"
            tip="A pair is accepted feedback whose right answer differs from the model's answer: the right answer is preferred. Test examples stay out, so they remain unseen for scoring."
        >
            <FormControl width="wide">
                <p className="tabular-nums">
                    {pairs === null
                        ? "Counting…"
                        : `${count(pairs)} ${pairs === 1 ? "pair" : "pairs"} from accepted feedback · at least ${count(needed)} needed`}
                </p>
                <FieldError text={error} />
            </FormControl>
        </FormRow>
    );
}

function rewardsText(rewards: string[], judge: string | null | undefined): string {
    const names = rewards.length > 0 ? rewards.join(", ") : "No graders";
    return judge ? `${names} · the judge ${judge} runs beside the model` : names;
}

function RewardsRows({ run, error }: { run: TrainRun; error: string | undefined }) {
    const facts = run.info?.method_facts;
    const answers = run.generations;
    return (
        <>
            <FormRow
                id="train-rewards"
                label="Rewards"
                align="start"
                tip="Each sampled answer is scored by the graders set on the Evaluation tab; their main scores are the rewards. Change the graders there."
            >
                <FormControl width="wide">
                    {facts ? (
                        <p>{rewardsText(facts.rewards ?? [], facts.judge)}</p>
                    ) : (
                        <SkeletonText label="Loading the rewards" lines={1} />
                    )}
                    <FieldError text={error} />
                </FormControl>
            </FormRow>
            <FormRow
                id="train-generations"
                label="Answers per prompt"
                align="start"
                tip="How many answers the model samples for each prompt to compare. More answers give a clearer signal and cost more."
            >
                <FormControl>
                    <PickSelect
                        id="train-generations"
                        value={String(answers)}
                        onChange={(next) => run.setGenerations(Number(next))}
                        options={GENERATION_CHOICES.map((value) => ({
                            value: String(value),
                            label: String(value),
                            meta: `about ${value * GRPO_WORK_PER_ANSWER}× the time of SFT`,
                        }))}
                    />
                    <p className="text-sm text-muted-foreground">
                        {`Every step samples ${answers} answers per prompt of up to ${count(facts?.completion_tokens ?? 256)} tokens and scores each one, so a run takes about ${answers * GRPO_WORK_PER_ANSWER} times as long as supervised fine-tuning on the same rows. The time on the right includes it.`}
                    </p>
                </FormControl>
            </FormRow>
        </>
    );
}

export function MethodRow({
    run,
    versions,
    error,
}: {
    run: TrainRun;
    versions: VersionInfo[];
    error: string | undefined;
}) {
    return (
        <>
            {run.method === "dpo" ? (
                <PairsRow run={run} error={error} />
            ) : (
                <RewardsRows run={run} error={error} />
            )}
            <StartRow run={run} versions={versions} />
        </>
    );
}
