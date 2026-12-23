import { InfoTip } from "obp-ui";
import type { ReactNode } from "react";
import type { AnswerSide, ExampleAnswer, VersionInfo } from "~/api/client";
import { SkeletonRows } from "~/components/Skeletons";
import { percent } from "~/lib/format";
import { metricName } from "~/lib/metrics";

export type Split = NonNullable<VersionInfo["held_out"]>;

export const ANSWERS_PAGE = 10;

const ROLE_NAMES: Record<string, string> = { user: "User", assistant: "Assistant" };

export function ResultsHeading({
    title,
    tip,
    summary,
}: {
    title: string;
    tip: ReactNode;
    summary?: ReactNode;
}) {
    return (
        <div>
            <div className="flex items-center gap-1.5">
                <h3 className="text-base font-semibold">{title}</h3>
                <InfoTip label={`About ${title.toLowerCase()}`}>{tip}</InfoTip>
            </div>
            {summary && <p className="text-sm text-muted-foreground tabular-nums">{summary}</p>}
        </div>
    );
}

export function SideScores({ side, main }: { side: AnswerSide; main: string | null | undefined }) {
    const ordered = Object.entries(side.scores).sort(([left], [right]) =>
        left === main ? -1 : right === main ? 1 : left.localeCompare(right),
    );
    return (
        <p className="flex flex-wrap gap-x-3 text-sm text-muted-foreground tabular-nums">
            {ordered.map(([metric, value]) => (
                <span key={metric} className={metric === main ? "text-foreground" : undefined}>
                    {`${metricName(metric)} ${percent(value)}`}
                </span>
            ))}
        </p>
    );
}

export function AnswerColumn({
    title,
    side,
    text,
    main,
}: {
    title: string;
    side?: AnswerSide | null;
    text?: string;
    main?: string | null;
}) {
    return (
        <div className="flex min-w-0 flex-col gap-1">
            <span className="font-medium">{title}</span>
            {side && <SideScores side={side} main={main} />}
            <p className="whitespace-pre-wrap break-words text-base">
                {side ? side.answer || "(empty)" : (text ?? "–")}
            </p>
            {side?.reason && (
                <p className="text-sm text-muted-foreground">{`Judge: ${side.reason}`}</p>
            )}
        </div>
    );
}

export function Conversation({ example }: { example: ExampleAnswer }) {
    return (
        <div className="flex flex-col gap-1">
            {example.messages.map((turn, index) => (
                <p
                    key={`${index}:${turn.role}`}
                    className="whitespace-pre-wrap break-words text-base"
                >
                    <span className="font-medium">{`${ROLE_NAMES[turn.role] ?? turn.role}: `}</span>
                    {turn.content}
                </p>
            ))}
        </div>
    );
}

export function AnswersLoading() {
    return (
        <SkeletonRows
            label="Loading answers"
            rows={4}
            lines={3}
            className="rounded-md border px-4"
            rowClassName="py-4"
        />
    );
}

export type ViewProps = { slug: string; version: VersionInfo };
