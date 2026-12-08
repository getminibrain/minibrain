import { IconDeviceFloppy, IconPlus, IconTrash } from "@tabler/icons-react";
import { Button, Input, SettingsRow, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import { type FormEvent, type ReactNode, useMemo, useState } from "react";

type Folder = { id: number; path: string };

let next = 0;

function folder(path: string): Folder {
    next += 1;
    return { id: next, path };
}

function problemOf(path: string, others: string[]): string | null {
    const clean = path.trim();
    if (!clean) {
        return null;
    }
    if (!clean.startsWith("/") && !clean.startsWith("~")) {
        return "Give the full path, starting with /";
    }
    const bare = clean.replace(/\/+$/, "") || "/";
    return others.some((other) => (other.trim().replace(/\/+$/, "") || "/") === bare)
        ? "Already listed"
        : null;
}

export function FolderListRow({
    id,
    anchor,
    label,
    description,
    folders,
    placeholder,
    saving,
    error,
    onSave,
}: {
    id: string;
    anchor: string;
    label: ReactNode;
    description: ReactNode;
    folders: string[];
    placeholder: string;
    saving: boolean;
    error: ReactNode;
    onSave: (folders: string[], done: () => void) => void;
}) {
    const [draft, setDraft] = useState<Folder[] | null>(null);
    const saved = useMemo(() => (folders.length > 0 ? folders : [""]).map(folder), [folders]);
    const rows = draft ?? saved;
    const paths = rows.map((row) => row.path);
    const problems = paths.map((path, position) => problemOf(path, paths.slice(0, position)));
    const kept = paths.map((path) => path.trim()).filter(Boolean);
    const changed = draft !== null && kept.join("\n") !== folders.join("\n");
    const set = (id: number, path: string) =>
        setDraft(rows.map((row) => (row.id === id ? { id, path } : row)));
    const remove = (id: number) => setDraft(rows.filter((row) => row.id !== id));
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (problems.every((problem) => problem === null)) {
            onSave(kept, () => setDraft(kept.length > 0 ? kept.map(folder) : [folder("")]));
        }
    };
    return (
        <form onSubmit={submit} noValidate>
            <SettingsRow
                id={id}
                anchor={anchor}
                wide
                label={label}
                description={description}
                error={error}
                control={
                    <div className="flex w-full flex-col gap-2">
                        <ul aria-label="Folders" className="flex flex-col gap-2">
                            {rows.map(({ id: key, path }, position) => (
                                <li key={key} className="flex flex-col gap-1">
                                    <span className="flex items-center gap-1">
                                        <Input
                                            id={position === 0 ? id : undefined}
                                            aria-label={`Folder ${position + 1}`}
                                            value={path}
                                            placeholder={position === 0 ? placeholder : "/srv/more"}
                                            onChange={(event) => set(key, event.target.value)}
                                            aria-invalid={Boolean(problems[position])}
                                            className="font-mono"
                                        />
                                        <Tooltip>
                                            <TooltipTrigger asChild>
                                                <Button
                                                    type="button"
                                                    variant="ghost"
                                                    size="icon"
                                                    aria-label={`Remove ${path || "this folder"}`}
                                                    onClick={() => remove(key)}
                                                >
                                                    <IconTrash />
                                                </Button>
                                            </TooltipTrigger>
                                            <TooltipContent>Remove</TooltipContent>
                                        </Tooltip>
                                    </span>
                                    {problems[position] && (
                                        <span className="text-sm text-destructive">
                                            {problems[position]}
                                        </span>
                                    )}
                                </li>
                            ))}
                        </ul>
                        <span className="flex items-center gap-2">
                            <Button
                                type="button"
                                variant="outline"
                                onClick={() => setDraft([...rows, folder("")])}
                            >
                                <IconPlus aria-hidden="true" />
                                Add folder
                            </Button>
                            {changed && (
                                <Button type="submit" loading={saving}>
                                    <IconDeviceFloppy aria-hidden="true" />
                                    Save
                                </Button>
                            )}
                        </span>
                    </div>
                }
            />
        </form>
    );
}
