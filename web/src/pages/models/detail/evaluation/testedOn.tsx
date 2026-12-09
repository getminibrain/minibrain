import {
    IconChevronDown,
    IconFileImport,
    IconMessage,
    IconPencil,
    IconPlus,
    IconTableImport,
} from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
} from "obp-ui";
import type { ModelDetail, ModelRow } from "~/api/client";
import { playgroundHref } from "~/lib/modelLinks";
import { AddExampleDialog } from "./addExample";
import { ImportExamplesDialog, PickExamplesDialog } from "./goldenSet";

export type Adding = "write" | "import" | "pick" | null;

export function AddExamplesMenu({
    row,
    detail,
    onAdd,
}: {
    row: ModelRow;
    detail: ModelDetail;
    onAdd: (adding: Adding) => void;
}) {
    const router = useRouter();
    const data = Boolean(detail.dataset_version);
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline">
                    <IconPlus aria-hidden="true" />
                    Add test examples
                    <IconChevronDown aria-hidden="true" />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
                <DropdownMenuItem onSelect={() => onAdd("write")}>
                    <IconPencil />
                    Write one…
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => onAdd("import")}>
                    <IconFileImport />
                    Import a file…
                </DropdownMenuItem>
                <DropdownMenuItem
                    disabled={!data}
                    className={data ? undefined : "items-start"}
                    onSelect={() => onAdd("pick")}
                >
                    <IconTableImport className={data ? undefined : "mt-0.5"} />
                    <span className="flex flex-col">
                        <span>Pick from the dataset…</span>
                        {!data && (
                            <span className="text-sm whitespace-normal text-muted-foreground">
                                This model has no data yet.
                            </span>
                        )}
                    </span>
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => router.history.push(playgroundHref(row.key))}>
                    <IconMessage />
                    Save from the Playground
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export function ExampleDialogs({
    detail,
    adding,
    onAdding,
}: {
    detail: ModelDetail;
    adding: Adding;
    onAdding: (adding: Adding) => void;
}) {
    return (
        <>
            <AddExampleDialog
                detail={detail}
                open={adding === "write"}
                onOpenChange={(open) => onAdding(open ? "write" : null)}
            />
            <ImportExamplesDialog
                detail={detail}
                open={adding === "import"}
                onOpenChange={(open) => onAdding(open ? "import" : null)}
            />
            <PickExamplesDialog
                detail={detail}
                open={adding === "pick"}
                onOpenChange={(open) => onAdding(open ? "pick" : null)}
            />
        </>
    );
}
