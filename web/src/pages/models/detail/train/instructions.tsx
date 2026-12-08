import { useQuery } from "@tanstack/react-query";
import { Tooltip, TooltipContent, TooltipTrigger, cn, useDebounced } from "obp-ui";
import { type ModelDetail, api, unwrap } from "~/api/client";
import { FormControl, FormError, FormRow } from "~/components/FormRows";
import { InstructionsField } from "~/components/InstructionsField";
import { count } from "~/lib/format";

const INSTRUCTIONS_ANCHOR = "instructions";

export const MAX_INSTRUCTIONS = 32000;

const CHARACTERS_PER_TOKEN = 4;

const COUNT_AFTER_MS = 400;

const COUNTER_FROM = 0.9;

type Counted = {
    tokens: number | null;
    reason: string | null;
    context_tokens: number | null;
};

function useInstructionTokens(slug: string, text: string): Counted | undefined {
    const settled = useDebounced(text, COUNT_AFTER_MS);
    const counted = useQuery({
        queryKey: ["instruction-tokens", slug, settled],
        queryFn: () =>
            unwrap(
                api.POST("/api/models/{name}/instructions/tokens", {
                    params: { path: { name: slug } },
                    body: { text: settled },
                }),
            ),
        placeholderData: (previous) => previous,
        staleTime: Number.POSITIVE_INFINITY,
        retry: false,
    });
    return counted.data;
}

function tokensShown(length: number, counted: Counted | undefined): string {
    if (counted === undefined) {
        return `≈ ${count(Math.ceil(length / CHARACTERS_PER_TOKEN))}`;
    }
    return counted.tokens === null ? "–" : count(counted.tokens);
}

function tokenText(length: number, counted: Counted | undefined): string {
    const tokens = tokensShown(length, counted);
    const context = counted?.context_tokens;
    return context ? `${tokens} of ${count(context)} tokens` : `${tokens} tokens`;
}

function InstructionsCount({ length, counted }: { length: number; counted: Counted | undefined }) {
    const nearLimit = length >= MAX_INSTRUCTIONS * COUNTER_FROM;
    const context = counted?.context_tokens;
    const overContext =
        context !== null && context !== undefined && (counted?.tokens ?? 0) > context;
    const className = cn(
        "ml-auto text-sm tabular-nums",
        length >= MAX_INSTRUCTIONS || overContext ? "text-destructive" : "text-muted-foreground",
    );
    const text = (
        <>
            {tokenText(length, counted)}
            {nearLimit && ` · ${count(length)} / ${count(MAX_INSTRUCTIONS)} characters`}
        </>
    );
    if (!counted?.reason) {
        return <span className={className}>{text}</span>;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <button type="button" className={cn(className, "rounded-sm")}>
                    {text}
                </button>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">{counted.reason}</TooltipContent>
        </Tooltip>
    );
}

function TokenCount({ slug, text }: { slug: string; text: string }) {
    const counted = useInstructionTokens(slug, text);
    return <InstructionsCount length={text.length} counted={counted} />;
}

function ResetLink({ label, onClick }: { label: string; onClick: () => void }) {
    return (
        <button
            type="button"
            className="w-fit rounded-sm text-sm text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            onClick={onClick}
        >
            {label}
        </button>
    );
}

export function InstructionsRow({
    detail,
    fallback,
    text,
    error,
    onText,
}: {
    detail: ModelDetail;
    fallback: string;
    text: string;
    error: string | undefined;
    onText: (text: string) => void;
}) {
    const baseline = detail.instructions || fallback;
    const changed = text.trim() !== baseline.trim();
    const custom = text.trim() !== fallback.trim();
    return (
        <FormRow
            id="train-instructions"
            label="Instructions"
            align="start"
            tip="The system prompt. The new version keeps its own copy, and later versions start from it."
        >
            <FormControl width="wide">
                <div id={INSTRUCTIONS_ANCHOR} className="flex scroll-my-24 flex-col gap-1.5">
                    <InstructionsField
                        id="train-instructions"
                        value={text}
                        maxLength={MAX_INSTRUCTIONS}
                        invalid={Boolean(error)}
                        placeholder={fallback}
                        baseline={baseline}
                        count={(draft) => <TokenCount slug={detail.slug} text={draft} />}
                        onChange={onText}
                    />
                    <div className="flex items-center gap-3">
                        {changed && baseline !== fallback && (
                            <ResetLink label="Reset to current" onClick={() => onText(baseline)} />
                        )}
                        {custom && (
                            <ResetLink label="Reset to default" onClick={() => onText(fallback)} />
                        )}
                        <TokenCount slug={detail.slug} text={text} />
                    </div>
                    <FormError text={error} />
                </div>
            </FormControl>
        </FormRow>
    );
}
