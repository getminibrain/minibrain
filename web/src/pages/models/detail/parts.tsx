import { IconCheck } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import { DataGrid, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import type { ReactNode } from "react";
import type { BaseModelDetail, ModelRow } from "~/api/client";
import { FILE_STATES } from "~/components/models/HealthStatus";
import { StatusText } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";

export function notRunningText(row: ModelRow): string {
    if (row.deployment.state === "starting") {
        return "Restarting after a failure";
    }
    const live =
        row.kind === "custom" && row.current_version !== null && row.current_version !== undefined
            ? `v${row.current_version}`
            : row.name;
    return `${live} is down: no machine is running it`;
}

type FileRow = {
    path: string;
    size: number;
    sha256: string | null;
    state?: BaseModelDetail["files"][number]["state"];
};

function FileHash({ file }: { file: FileRow }) {
    const state = file.state ?? "unchecked";
    const hash = (
        <span className="font-mono text-muted-foreground">
            {file.sha256 ? file.sha256.slice(0, 16) : "—"}
        </span>
    );
    if (state === "ok") {
        return (
            <Tooltip>
                <TooltipTrigger asChild>
                    <span className="inline-flex items-center gap-1.5 rounded-sm">
                        <IconCheck aria-hidden="true" className="size-4 shrink-0 text-success" />
                        <span className="sr-only">Matches: </span>
                        {hash}
                    </span>
                </TooltipTrigger>
                <TooltipContent>Matches the SHA-256 saved at install</TooltipContent>
            </Tooltip>
        );
    }
    if (state === "unchecked") {
        return file.sha256 ? (
            <Tooltip>
                <TooltipTrigger asChild>
                    <span className="rounded-sm">{hash}</span>
                </TooltipTrigger>
                <TooltipContent className="font-mono">{file.sha256}</TooltipContent>
            </Tooltip>
        ) : (
            hash
        );
    }
    return (
        <span className="inline-flex items-center gap-2">
            <StatusText tone={FILE_STATES[state].tone}>{FILE_STATES[state].label}</StatusText>
            {hash}
        </span>
    );
}

const FILE_COLUMNS: ColumnDef<FileRow, unknown>[] = [
    {
        header: "File",
        meta: { description: "The file's path within the model's files." },
        accessorKey: "path",
        cell: (info) => <span className="font-mono">{String(info.getValue())}</span>,
    },
    {
        header: "Size",
        meta: { description: "The file's size on disk." },
        accessorKey: "size",
        cell: (info) => <span className="tabular-nums">{bytes(Number(info.getValue()))}</span>,
    },
    {
        header: "SHA-256",
        meta: {
            description:
                "The start of the file's SHA-256, with a tick when it matches the one saved at install.",
        },
        id: "sha256",
        accessorFn: (file) => `${file.state ?? "unchecked"} ${file.sha256 ?? ""}`,
        cell: ({ row }) => <FileHash file={row.original} />,
    },
];

export function FileTable({
    files,
    empty,
    loading = false,
}: {
    files: FileRow[];
    empty: ReactNode;
    loading?: boolean;
}) {
    return (
        <DataGrid
            columns={FILE_COLUMNS}
            rows={files}
            getRowId={(file) => file.path}
            loading={loading}
            loadingLabel="Loading files"
            empty={empty}
        />
    );
}
