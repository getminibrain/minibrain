import { IconDots, IconPencil } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuTrigger,
    InfoTip,
    Input,
    TagInput,
    Textarea,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import type { LabelCount } from "~/api/client";
import { dataKeys } from "~/api/dataQueries";
import { keys, useAllModels, useSources } from "~/api/queries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { MAX_TAGS, TAGS_HINT, editableTags, tagText, useDataTags } from "~/components/Tags";
import { modelPageHref } from "~/lib/modelLinks";
import { type WidthOptions, useResizableWidth } from "~/lib/useResizableWidth";
import { Clipped } from "../models/detail/facts";
import { splitTags } from "../models/dialogs";
import { sourceNameProblem } from "./catalogue";

export const FILL = "flex min-h-0 flex-1 flex-col";

export const FILL_GRID = "min-h-64 flex-1 rounded-lg bg-card [--data-grid-surface:var(--card)]";

export type Described = { name: string; description: string; tags: string[] };

export function GroupHeader({
    title,
    tip,
    action,
}: {
    title: string;
    tip: ReactNode;
    action?: ReactNode;
}) {
    return (
        <header className="flex items-start justify-between gap-6">
            <div className="flex min-w-0 items-center gap-2">
                <h2 className="text-2xl font-semibold">{title}</h2>
                <InfoTip label={`About ${title.toLowerCase()}`} side="right">
                    {tip}
                </InfoTip>
            </div>
            {action}
        </header>
    );
}

export function useDataRefresh() {
    const client = useQueryClient();
    return () =>
        Promise.all([
            client.invalidateQueries({ queryKey: keys.datasets }),
            client.invalidateQueries({ queryKey: keys.sources }),
            client.invalidateQueries({ queryKey: dataKeys.datasetFolders }),
            client.invalidateQueries({ queryKey: keys.allModels }),
            client.invalidateQueries({ queryKey: ["model"] }),
        ]);
}

export function useSourceNameProblem(name: string, except?: number): string | null {
    const sources = useSources();
    return sourceNameProblem(sources.data ?? [], name, except);
}

export function useModelNames() {
    const models = useAllModels();
    const names = new Map((models.data ?? []).map((row) => [row.key, row.name]));
    return (slug: string) => names.get(slug) ?? slug;
}

export function modelHref(slug: string): string {
    return modelPageHref(slug);
}

export function DescriptionPart({ text, onEdit }: { text: string; onEdit?: () => void }) {
    return (
        <AboutPart
            title="Description"
            action={
                onEdit && (
                    <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label="Edit description and tags"
                        onClick={onEdit}
                    >
                        <IconPencil />
                    </Button>
                )
            }
        >
            {text ? (
                <p className="break-words whitespace-pre-line">{text}</p>
            ) : (
                <p className="text-faint">No description</p>
            )}
        </AboutPart>
    );
}

export function ItemHeader({
    title,
    icon,
    kind,
    described,
    detail,
    actions,
}: {
    title: ReactNode;
    icon?: ReactNode;
    kind?: string | null;
    described?: Described;
    detail?: ReactNode;
    actions?: ReactNode;
}) {
    const meta: { key: string; node: ReactNode }[] = [
        ...(kind ? [{ key: "kind", node: kind }] : []),
        ...(described && detail ? [{ key: "detail", node: detail }] : []),
        ...(described
            ? described.tags.map((tag) => ({ key: `tag:${tag}`, node: tagText(tag) }))
            : []),
    ];
    return (
        <header className="flex items-center justify-between gap-6">
            <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex h-8 min-w-0 items-center gap-3">
                    <h2 className="flex min-w-0 items-center gap-2 text-xl font-semibold">
                        {icon && (
                            <span
                                aria-hidden="true"
                                className="flex shrink-0 text-muted-foreground [&>svg]:size-5"
                            >
                                {icon}
                            </span>
                        )}
                        <span className="truncate">{title}</span>
                    </h2>
                    {meta.length > 0 && (
                        <span className="min-w-0 truncate text-sm text-muted-foreground">
                            {meta.map((item, index) => (
                                <Fragment key={item.key}>
                                    {index > 0 && " · "}
                                    {item.node}
                                </Fragment>
                            ))}
                        </span>
                    )}
                </div>
                {!described && detail && <p className="truncate text-muted-foreground">{detail}</p>}
            </div>
            {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
    );
}

const HANDLE_AXES = {
    x: "inset-y-0 -right-1 w-2 cursor-col-resize after:inset-y-0 after:left-1/2 after:w-0.5 after:-translate-x-1/2",
    y: "inset-x-0 -bottom-1 h-2 cursor-row-resize after:inset-x-0 after:top-1/2 after:h-0.5 after:-translate-y-1/2",
};

export function ResizeHandle({
    label,
    width,
    axis = "x",
    className,
}: {
    label: string;
    width: ReturnType<typeof useResizableWidth>;
    axis?: "x" | "y";
    className?: string;
}) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <button
                    type="button"
                    aria-label={`Resize ${label}`}
                    onPointerDown={width.onPointerDown}
                    onKeyDown={width.onKeyDown}
                    onDoubleClick={width.reset}
                    className={cn(
                        "absolute z-10 touch-none outline-none select-none after:absolute hover:after:bg-primary focus-visible:after:bg-primary",
                        HANDLE_AXES[axis],
                        className,
                    )}
                />
            </TooltipTrigger>
            <TooltipContent side={axis === "x" ? "right" : "bottom"}>
                Drag to resize, double-click to reset
            </TooltipContent>
        </Tooltip>
    );
}

type SplitSide = {
    label: string;
    sizing: WidthOptions;
    widths: string;
    className: string;
};

const ABOUT_SIDE: SplitSide = {
    label: "About",
    sizing: { key: "minibrain.data.aboutWidth", initial: null, min: 280, max: 640 },
    widths: "@3xl/data:w-80 @min-[54rem]/detail:w-90 @6xl/detail:w-100",
    className: "gap-10",
};

export function SplitDetail({
    header,
    about,
    preview,
    side = ABOUT_SIDE,
}: {
    header: ReactNode;
    about: ReactNode;
    preview: ReactNode;
    side?: SplitSide;
}) {
    const width = useResizableWidth({ ...side.sizing, edge: "left" });
    return (
        <div className="@container/detail flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="shrink-0 border-b px-panel py-panel-gap">{header}</div>
            <div className="flex min-h-0 flex-1 flex-col @3xl/data:flex-row-reverse">
                <div
                    className={cn(
                        "relative flex shrink-0 flex-col border-b @3xl/data:border-b-0 @3xl/data:border-l",
                        width.width === null && side.widths,
                    )}
                    style={width.width === null ? undefined : { width: width.width }}
                >
                    <section
                        aria-label={side.label}
                        className={cn(
                            "flex min-h-0 flex-1 flex-col p-6 @3xl/data:overflow-y-auto",
                            side.className,
                        )}
                    >
                        {about}
                    </section>
                    <ResizeHandle
                        label={side.label}
                        width={width}
                        className="hidden right-auto -left-1 @3xl/data:block"
                    />
                </div>
                <div className="flex min-h-0 min-w-0 flex-1 flex-col p-3">
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-raised-edge bg-raised">
                        {preview}
                    </div>
                </div>
            </div>
        </div>
    );
}

export function AboutPart({
    title,
    tip,
    action,
    children,
}: {
    title: string;
    tip?: ReactNode;
    action?: ReactNode;
    children: ReactNode;
}) {
    return (
        <section className="flex min-w-0 flex-col gap-2">
            <div className="flex min-h-8 items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 font-semibold">
                    {title}
                    {tip && (
                        <InfoTip label={`About ${title.toLowerCase()}`} side="right">
                            {tip}
                        </InfoTip>
                    )}
                </h3>
                {action}
            </div>
            <div className="flex min-w-0 flex-col gap-2 pl-3">{children}</div>
        </section>
    );
}

export function PartAction({
    label,
    onClick,
    children,
}: {
    label: string;
    onClick: () => void;
    children: ReactNode;
}) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label={label} onClick={onClick}>
                    {children}
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

export function Facts({ children }: { children: ReactNode }) {
    return (
        <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 tabular-nums">
            {children}
        </dl>
    );
}

export function Fact({ label, value }: { label: string; value: ReactNode }) {
    return (
        <>
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="min-w-0 truncate">{value}</dd>
        </>
    );
}

export type EditFocus = "name" | "description";

export function EditDialog({
    item,
    focus,
    noun,
    problem,
    onFocusChange,
    onSave,
}: {
    item: Described;
    focus: EditFocus | null;
    noun: string;
    problem: (name: string) => string | null;
    onFocusChange: (focus: EditFocus | null) => void;
    onSave: (body: Described) => Promise<unknown>;
}) {
    const open = focus !== null;
    const onOpenChange = (next: boolean) => !next && onFocusChange(null);
    const nameField = useRef<HTMLInputElement>(null);
    const descriptionField = useRef<HTMLTextAreaElement>(null);
    const [name, setName] = useState(item.name);
    const [description, setDescription] = useState(item.description);
    const [tags, setTags] = useState(editableTags(item.tags));
    const suggested = useDataTags();
    useEffect(() => {
        if (open) {
            setName(item.name);
            setDescription(item.description);
            setTags(editableTags(item.tags));
        }
    }, [open, item]);
    const save = useMutation({
        mutationFn: () =>
            onSave({ name: name.trim(), description: description.trim(), tags: splitTags(tags) }),
        onSuccess: () => onOpenChange(false),
    });
    const clash = name.trim() ? problem(name) : null;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent
                className="sm:max-w-lg"
                initialFocus={focus === "description" ? descriptionField : nameField}
            >
                <form
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (!clash) {
                            save.mutate();
                        }
                    }}
                    className="contents"
                >
                    <DialogHeader>
                        <DialogTitle>{`Edit ${noun}`}</DialogTitle>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow id="data-edit-name" label="Name" align="start">
                            <FormControl width="full" error={clash}>
                                <Input
                                    ref={nameField}
                                    id="data-edit-name"
                                    value={name}
                                    maxLength={120}
                                    aria-invalid={clash ? true : undefined}
                                    onChange={(event) => setName(event.target.value)}
                                />
                            </FormControl>
                        </FormRow>
                        <FormRow id="data-edit-description" label="Description" align="start">
                            <Textarea
                                ref={descriptionField}
                                id="data-edit-description"
                                value={description}
                                maxLength={1000}
                                rows={3}
                                onChange={(event) => setDescription(event.target.value)}
                            />
                        </FormRow>
                        <FormRow id="data-edit-tags" label="Tags" align="start">
                            <FormControl width="full" hint={TAGS_HINT}>
                                <TagInput
                                    id="data-edit-tags"
                                    value={splitTags(tags)}
                                    suggestions={suggested}
                                    max={MAX_TAGS}
                                    onValueChange={(next) => setTags(next.join(", "))}
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={!name.trim() || !!clash}
                            loading={save.isPending}
                        >
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function ItemMenu({ name, children }: { name: string; children: ReactNode }) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline" size="icon" aria-label={`More actions for ${name}`}>
                    <IconDots />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
                {children}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

const SHOWN_LABELS = 10;

function percent(share: number): string {
    return `${(share * 100).toFixed(share < 0.1 ? 1 : 0)}%`;
}

function sizeText(rows: number, total: number): string {
    return `${rows.toLocaleString()} · ${percent(rows / total)}`;
}

export function LabelBalance({
    counts,
    labels,
    rows,
}: {
    counts: LabelCount[];
    labels: number;
    rows: number;
}) {
    const [all, setAll] = useState(false);
    const total = Math.max(
        rows,
        counts.reduce((sum, item) => sum + item.rows, 0),
    );
    const largest = counts[0]?.rows ?? 0;
    const shown = all ? counts : counts.slice(0, SHOWN_LABELS);
    const hidden = counts.length - shown.length;
    if (total === 0) {
        return <p className="text-muted-foreground">No labelled rows yet.</p>;
    }
    const sizes = shown.map((item) => sizeText(item.rows, total));
    const widest = Math.max(...sizes.map((text) => text.length), 1);
    return (
        <div className="flex flex-col gap-1">
            <table className="w-full table-fixed border-collapse">
                <caption className="sr-only">Rows per label</caption>
                <colgroup>
                    <col />
                    <col style={{ width: `${widest + 2}ch` }} />
                </colgroup>
                <thead className="sr-only">
                    <tr>
                        <th scope="col">Label</th>
                        <th scope="col">Rows and share</th>
                    </tr>
                </thead>
                <tbody>
                    {shown.map((item, index) => (
                        <tr key={item.label}>
                            <th scope="row" className="py-1 pr-3 text-left font-normal">
                                <Clipped text={item.label} className="block" />
                                <div
                                    aria-hidden="true"
                                    className="mt-1 h-1.5 rounded-r-sm bg-primary"
                                    style={{ width: `${(item.rows / largest) * 100}%` }}
                                />
                            </th>
                            <td className="py-1 text-right align-top text-sm whitespace-nowrap text-muted-foreground tabular-nums">
                                {sizes[index]}
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            {(hidden > 0 || all) && counts.length > SHOWN_LABELS && (
                <div>
                    <Button variant="link" className="h-auto px-0" onClick={() => setAll(!all)}>
                        {all
                            ? "Show the top 10"
                            : labels > counts.length
                              ? `Show the top ${counts.length.toLocaleString()} of ${labels.toLocaleString()} labels`
                              : `Show all ${counts.length.toLocaleString()} labels`}
                    </Button>
                </div>
            )}
        </div>
    );
}
