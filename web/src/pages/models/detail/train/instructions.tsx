import { IconArrowsMaximize, IconGitCompare, IconPencil } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    MarkdownDiff,
    MarkdownEditor,
    type MarkdownEditorHandle,
    PickSelect,
    Textarea,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
    markdownOutline,
} from "obp-ui";
import { useMemo, useRef, useState } from "react";
import { type ModelDetail, api, unwrap } from "~/api/client";
import { FormControl, FormRow } from "~/components/FormRows";
import { count } from "~/lib/format";
import { useDebounced } from "~/lib/useDebounced";

const INSTRUCTIONS_ANCHOR = "instructions";

export const MAX_INSTRUCTIONS = 32000;

const CHARACTERS_PER_TOKEN = 4;

const COUNT_AFTER_MS = 400;

const COUNTER_FROM = 0.9;

const SECTIONS_FROM = 2;

export function FieldError({ text }: { text: string | undefined }) {
    return text ? <p className="text-sm text-destructive">{text}</p> : null;
}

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

function InstructionsChanges({ baseline, text }: { baseline: string; text: string }) {
    if (text.trim() === baseline.trim()) {
        return (
            <p className="flex-1 rounded-md border border-input bg-input-background px-2.5 py-1.5 text-base text-muted-foreground">
                Same as the current instructions.
            </p>
        );
    }
    return (
        <MarkdownDiff
            aria-label="Changes from the current instructions"
            original={baseline}
            value={text}
            fill
        />
    );
}

function InstructionsEditor({
    text,
    baseline,
    placeholder,
    counted,
    onText,
}: {
    text: string;
    baseline: string;
    placeholder: string;
    counted: Counted | undefined;
    onText: (text: string) => void;
}) {
    const [open, setOpen] = useState(false);
    const [editing, setEditing] = useState(true);
    const [topLine, setTopLine] = useState(1);
    const editor = useRef<MarkdownEditorHandle>(null);
    const headings = useMemo(() => markdownOutline(text), [text]);
    const current = headings.filter((heading) => heading.line <= topLine).at(-1);
    const show = () => {
        setEditing(true);
        setTopLine(1);
        setOpen(true);
    };
    return (
        <Dialog open={open} onOpenChange={setOpen}>
            <Button type="button" variant="ghost" size="sm" onClick={show}>
                <IconArrowsMaximize />
                Expand
            </Button>
            <DialogContent
                className="flex h-[min(60rem,calc(100dvh-4rem))] flex-col sm:max-w-6xl"
                initialFocus={false}
            >
                <DialogHeader className="flex-row items-center gap-3 pr-10">
                    <DialogTitle>Instructions</DialogTitle>
                    {editing && headings.length >= SECTIONS_FROM && (
                        <div className="ml-auto w-64">
                            <PickSelect
                                id="instructions-section"
                                value={current ? String(current.line) : null}
                                placeholder="Jump to section"
                                compact
                                options={headings.map((heading) => ({
                                    value: String(heading.line),
                                    label: heading.title,
                                }))}
                                onChange={(line) => editor.current?.scrollToLine(Number(line))}
                            />
                        </div>
                    )}
                    <Button
                        type="button"
                        variant="outline"
                        className={
                            editing && headings.length >= SECTIONS_FROM ? undefined : "ml-auto"
                        }
                        onClick={() => setEditing(!editing)}
                    >
                        {editing ? <IconGitCompare /> : <IconPencil />}
                        {editing ? "Compare with current" : "Back to editing"}
                    </Button>
                </DialogHeader>
                <div className="flex min-h-0 flex-1 gap-6">
                    <div hidden={!editing} className="flex min-w-0 flex-1 flex-col">
                        <MarkdownEditor
                            ref={editor}
                            aria-label="Instructions"
                            value={text}
                            maxLength={MAX_INSTRUCTIONS}
                            placeholder={placeholder}
                            onValueChange={onText}
                            onTopLineChange={setTopLine}
                            autoFocus
                            fill
                        />
                    </div>
                    {!editing && <InstructionsChanges baseline={baseline} text={text} />}
                </div>
                <DialogFooter className="items-center">
                    <InstructionsCount length={text.length} counted={counted} />
                    <Button type="button" onClick={() => setOpen(false)}>
                        Done
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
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
    const counted = useInstructionTokens(detail.slug, text);
    return (
        <FormRow
            id="train-instructions"
            label="Instructions"
            align="start"
            tip="The system prompt. The new version keeps its own copy, and later versions start from it."
        >
            <FormControl width="wide">
                <div id={INSTRUCTIONS_ANCHOR} className="flex scroll-my-24 flex-col gap-1.5">
                    <Textarea
                        id="train-instructions"
                        className="max-h-[calc(12lh+0.875rem)] min-h-[calc(4lh+0.875rem)] overflow-y-auto"
                        value={text}
                        maxLength={MAX_INSTRUCTIONS}
                        aria-invalid={error ? true : undefined}
                        placeholder={fallback}
                        onChange={(event) => onText(event.target.value)}
                    />
                    <div className="flex items-center gap-3">
                        <InstructionsEditor
                            text={text}
                            baseline={baseline}
                            placeholder={fallback}
                            counted={counted}
                            onText={onText}
                        />
                        {changed && baseline !== fallback && (
                            <ResetLink label="Reset to current" onClick={() => onText(baseline)} />
                        )}
                        {custom && (
                            <ResetLink label="Reset to default" onClick={() => onText(fallback)} />
                        )}
                        <InstructionsCount length={text.length} counted={counted} />
                    </div>
                    <FieldError text={error} />
                </div>
            </FormControl>
        </FormRow>
    );
}
