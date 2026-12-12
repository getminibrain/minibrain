import { IconDeviceFloppy, IconPencil, IconX } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    Link,
    TagInput,
    Textarea,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import { FormHint } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { MAX_TAGS, TAGS_HINT, editableTags, useModelTags } from "~/components/Tags";
import { useCan } from "~/lib/access";
import { splitTags, useModelsRefresh } from "../dialogs";

type EditKind = "description" | "tags";

const EDIT_TITLES: Record<EditKind, string> = { description: "Description", tags: "Tags" };

const EDIT_HINTS: Record<EditKind, string> = {
    description: "What the model does and for whom. It shows under its name and in search.",
    tags: "Group and filter models on Models. Use key:value for structure, such as team:fraud.",
};

function sameTags(left: string[], right: string[]): boolean {
    return left.length === right.length && left.every((tag, index) => tag === right[index]);
}

function EditDialog({
    row,
    kind,
    open,
    onOpenChange,
}: {
    row: ModelRow;
    kind: EditKind;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const refresh = useModelsRefresh();
    const startTags = splitTags(editableTags(row.tags));
    const startText = row.description ?? "";
    const [tags, setTags] = useState<string[]>(startTags);
    const suggested = useModelTags();
    const [text, setText] = useState(startText);
    const save = useMutation({
        mutationFn: async (): Promise<unknown> => {
            const body = kind === "tags" ? { tags } : { description: text.trim() };
            return unwrap(
                api.PATCH("/api/models/{name}", { params: { path: { name: row.key } }, body }),
            );
        },
        onSuccess: async () => {
            await refresh();
            onOpenChange(false);
        },
    });
    const changed = kind === "tags" ? !sameTags(tags, startTags) : text.trim() !== startText.trim();
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (changed) {
            save.mutate();
        }
    };
    const id = `edit-${kind}`;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <form onSubmit={submit} className="contents" noValidate>
                    <DialogHeader>
                        <DialogTitle>{`${EDIT_TITLES[kind]} of ${row.name}`}</DialogTitle>
                        <DialogDescription>{EDIT_HINTS[kind]}</DialogDescription>
                    </DialogHeader>
                    <div className="flex flex-col gap-label">
                        <Label htmlFor={id} className="sr-only">
                            {EDIT_TITLES[kind]}
                        </Label>
                        {kind === "tags" ? (
                            <TagInput
                                id={id}
                                className="min-h-24 items-start"
                                value={tags}
                                suggestions={suggested}
                                max={MAX_TAGS}
                                onValueChange={setTags}
                            />
                        ) : (
                            <Textarea
                                id={id}
                                autoFocus
                                className="min-h-32"
                                value={text}
                                onChange={(event) => setText(event.target.value)}
                            />
                        )}
                        {kind === "tags" && <FormHint>{TAGS_HINT}</FormHint>}
                    </div>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button type="submit" disabled={!changed} loading={save.isPending}>
                            <IconDeviceFloppy aria-hidden="true" />
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

const PENCIL =
    "text-muted-foreground opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100 hover:text-foreground data-popup-open:opacity-100 [@media(hover:none)]:opacity-100";

function EditPencil({ row, kind }: { row: ModelRow; kind: EditKind }) {
    const [open, setOpen] = useState(false);
    const label = `Edit ${EDIT_TITLES[kind].toLowerCase()}`;
    return (
        <>
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label={label}
                        className={PENCIL}
                        onClick={() => setOpen(true)}
                    >
                        <IconPencil />
                    </Button>
                </TooltipTrigger>
                <TooltipContent>{label}</TooltipContent>
            </Tooltip>
            {open && <EditDialog row={row} kind={kind} open={open} onOpenChange={setOpen} />}
        </>
    );
}

export function EditButton({ label, onClick }: { label: string; onClick: () => void }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={label}
                    className={PENCIL}
                    onClick={onClick}
                >
                    <IconPencil />
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

export function EditLink({ href, label }: { href: string; label: string }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={label}
                    className={PENCIL}
                    asChild
                >
                    <Link href={href}>
                        <IconPencil />
                    </Link>
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

export function useEdit(row: ModelRow) {
    const can = useCan();
    const allowed = row.kind === "base" ? can.admin : can.build;
    return (kind: EditKind) => (allowed ? <EditPencil row={row} kind={kind} /> : undefined);
}
