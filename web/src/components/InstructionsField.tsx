import {
    IconArrowsDiagonal,
    IconCheck,
    IconGitCompare,
    IconPencil,
    IconX,
} from "@tabler/icons-react";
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
import { type ReactNode, useLayoutEffect, useMemo, useRef, useState } from "react";

const SECTIONS_FROM = 2;

const GROWS = "min-h-[calc(3lh+0.875rem)] max-h-[calc(15lh+0.875rem)]";

function useGrowing() {
    const area = useRef<HTMLTextAreaElement>(null);
    useLayoutEffect(() => {
        const node = area.current;
        if (!node || CSS.supports("field-sizing", "content")) {
            return;
        }
        node.style.height = "auto";
        node.style.height = `${node.scrollHeight + node.offsetHeight - node.clientHeight}px`;
    });
    return area;
}

function Changes({ baseline, text }: { baseline: string; text: string }) {
    if (text.trim() === baseline.trim()) {
        return (
            <p className="flex-1 rounded-md border border-input bg-input-background px-2.5 py-1.5 text-muted-foreground">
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

function ExpandedEditor({
    open,
    title,
    value,
    placeholder,
    maxLength,
    baseline,
    count,
    onOpenChange,
    onDone,
}: {
    open: boolean;
    title: string;
    value: string;
    placeholder?: string;
    maxLength?: number;
    baseline?: string;
    count?: (text: string) => ReactNode;
    onOpenChange: (open: boolean) => void;
    onDone: (text: string) => void;
}) {
    const [draft, setDraft] = useState(value);
    const [editing, setEditing] = useState(true);
    const [topLine, setTopLine] = useState(1);
    const editor = useRef<MarkdownEditorHandle>(null);
    const headings = useMemo(() => markdownOutline(draft), [draft]);
    const current = headings.filter((heading) => heading.line <= topLine).at(-1);
    const sections = editing && headings.length >= SECTIONS_FROM;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent
                className="flex h-[min(60rem,calc(100dvh-4rem))] flex-col sm:max-w-6xl"
                initialFocus={false}
            >
                <DialogHeader className="flex-row items-center gap-3 pr-10">
                    <DialogTitle>{title}</DialogTitle>
                    {sections && (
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
                    {baseline !== undefined && (
                        <Button
                            type="button"
                            variant="outline"
                            className={sections ? undefined : "ml-auto"}
                            onClick={() => setEditing(!editing)}
                        >
                            {editing ? <IconGitCompare /> : <IconPencil />}
                            {editing ? "Compare with current" : "Back to editing"}
                        </Button>
                    )}
                </DialogHeader>
                <div className="flex min-h-0 flex-1 gap-6">
                    <div hidden={!editing} className="flex min-w-0 flex-1 flex-col">
                        <MarkdownEditor
                            ref={editor}
                            aria-label={title}
                            value={draft}
                            maxLength={maxLength}
                            placeholder={placeholder}
                            onValueChange={setDraft}
                            onTopLineChange={setTopLine}
                            autoFocus
                            fill
                        />
                    </div>
                    {!editing && baseline !== undefined && (
                        <Changes baseline={baseline} text={draft} />
                    )}
                </div>
                <DialogFooter className="items-center">
                    <span className="mr-auto flex min-w-0 items-center">{count?.(draft)}</span>
                    <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                        <IconX />
                        Cancel
                    </Button>
                    <Button type="button" onClick={() => onDone(draft)}>
                        <IconCheck />
                        Done
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function InstructionsField({
    id,
    value,
    onChange,
    title = "Instructions",
    placeholder,
    maxLength,
    invalid = false,
    autoFocus = false,
    baseline,
    count,
}: {
    id: string;
    value: string;
    onChange: (next: string) => void;
    title?: string;
    placeholder?: string;
    maxLength?: number;
    invalid?: boolean;
    autoFocus?: boolean;
    baseline?: string;
    count?: (text: string) => ReactNode;
}) {
    const [expanded, setExpanded] = useState(false);
    const [opened, setOpened] = useState(0);
    const area = useGrowing();
    const expand = () => {
        setOpened((times) => times + 1);
        setExpanded(true);
    };
    const done = (text: string) => {
        onChange(text);
        setExpanded(false);
        area.current?.focus();
    };
    return (
        <div className="relative w-full">
            <Textarea
                ref={area}
                id={id}
                value={value}
                maxLength={maxLength}
                autoFocus={autoFocus}
                placeholder={placeholder}
                aria-invalid={invalid || undefined}
                className={cn(GROWS, "resize-none overflow-y-auto pr-10")}
                onChange={(event) => onChange(event.target.value)}
            />
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Expand ${title.toLowerCase()}`}
                        aria-haspopup="dialog"
                        className="absolute top-1 right-1 text-muted-foreground"
                        onClick={expand}
                    >
                        <IconArrowsDiagonal />
                    </Button>
                </TooltipTrigger>
                <TooltipContent>Expand</TooltipContent>
            </Tooltip>
            <ExpandedEditor
                key={opened}
                open={expanded}
                title={title}
                value={value}
                placeholder={placeholder}
                maxLength={maxLength}
                baseline={baseline}
                count={count}
                onOpenChange={setExpanded}
                onDone={done}
            />
        </div>
    );
}
