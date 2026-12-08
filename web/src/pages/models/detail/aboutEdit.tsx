import { IconPencil } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Input,
    Label,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { TAGS_HINT, editableTags } from "~/components/Tags";
import { useCan } from "~/lib/access";
import { splitTags, useModelsRefresh } from "../dialogs";

type EditKind = "description" | "tags";

const EDIT_TITLES: Record<EditKind, string> = { description: "Description", tags: "Tags" };

function EditForm({
    row,
    kind,
    onDone,
}: {
    row: ModelRow;
    kind: EditKind;
    onDone: () => void;
}) {
    const refresh = useModelsRefresh();
    const [text, setText] = useState(
        kind === "tags" ? editableTags(row.tags) : (row.description ?? ""),
    );
    const save = useMutation({
        mutationFn: async (): Promise<unknown> => {
            const body = kind === "tags" ? { tags: splitTags(text) } : { description: text.trim() };
            return unwrap(
                api.PATCH("/api/models/{name}", { params: { path: { name: row.key } }, body }),
            );
        },
        onSuccess: async () => {
            await refresh();
            onDone();
        },
    });
    const id = `edit-${kind}`;
    return (
        <form
            className="flex flex-col gap-3"
            onSubmit={(event) => {
                event.preventDefault();
                save.mutate();
            }}
        >
            <div className="flex flex-col gap-label">
                <Label htmlFor={id}>{EDIT_TITLES[kind]}</Label>
                <Input
                    id={id}
                    autoFocus
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                />
                {kind === "tags" && <p className="text-sm text-muted-foreground">{TAGS_HINT}</p>}
            </div>
            <ErrorLine error={save.error} />
            <div className="flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={onDone}>
                    Cancel
                </Button>
                <Button type="submit" loading={save.isPending}>
                    Save
                </Button>
            </div>
        </form>
    );
}

const PENCIL =
    "text-muted-foreground opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100 hover:text-foreground data-popup-open:opacity-100 [@media(hover:none)]:opacity-100";

function EditPencil({ row, kind }: { row: ModelRow; kind: EditKind }) {
    const [open, setOpen] = useState(false);
    const label = `Edit ${EDIT_TITLES[kind].toLowerCase()}`;
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <Tooltip>
                <TooltipTrigger asChild>
                    <PopoverTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label={label}
                            className={PENCIL}
                        >
                            <IconPencil />
                        </Button>
                    </PopoverTrigger>
                </TooltipTrigger>
                <TooltipContent>{label}</TooltipContent>
            </Tooltip>
            <PopoverContent align="start" className="w-80">
                {open && <EditForm row={row} kind={kind} onDone={() => setOpen(false)} />}
            </PopoverContent>
        </Popover>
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
