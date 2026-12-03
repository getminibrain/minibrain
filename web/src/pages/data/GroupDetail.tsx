import { IconChevronDown, IconPlus, IconUpload } from "@tabler/icons-react";
import { Button, DropZone, DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "obp-ui";
import type { ReactNode } from "react";
import type { DatasetSummary, SourceSummary } from "~/api/client";
import { BlockedButton } from "~/components/BlockedButton";
import { Stat } from "~/components/Section";
import { DATA_FILE_TYPES } from "~/lib/dataFiles";
import { count } from "~/lib/format";
import { bytes } from "~/lib/time";
import { type SourceBlocks, SourceChoices } from "./AddMenu";
import type { SourceAdder } from "./AddSource";
import { ConnectedGroup } from "./Connected";
import { FoldersGroup } from "./Folders";
import { HttpsGroup } from "./HttpsJson";
import { LakehouseGroup } from "./Lakehouse";
import { RouteCallsGroup } from "./RouteCalls";
import { SourceTable } from "./SourceTable";
import { type ItemRef, type SourceGroupId, groupOf } from "./catalogue";
import { FILL } from "./parts";

const GROUP_ADD: Record<SourceGroupId, string> = {
    upload: "Upload file",
    folder: "Add folder",
    s3: "Add bucket path",
    database: "Add database table",
    lakehouse: "Add lakehouse table",
    https: "Add URL",
    route: "Add route calls",
};

export function GroupAddButton({
    kind,
    blocks,
    busy,
    onAdd,
}: {
    kind: SourceGroupId;
    blocks: SourceBlocks;
    busy: boolean;
    onAdd: (kind: SourceGroupId) => void;
}) {
    const icon = kind === "upload" ? <IconUpload /> : <IconPlus />;
    const block = blocks[kind];
    if (block) {
        return (
            <BlockedButton reason={block.why}>
                {icon}
                {GROUP_ADD[kind]}
            </BlockedButton>
        );
    }
    return (
        <Button className="shrink-0" loading={busy} onClick={() => onAdd(kind)}>
            {icon}
            {GROUP_ADD[kind]}
        </Button>
    );
}

export function AddSourceButton({
    blocks,
    busy,
    onAdd,
}: {
    blocks: SourceBlocks;
    busy: boolean;
    onAdd: (kind: SourceGroupId) => void;
}) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button className="shrink-0" loading={busy}>
                    <IconPlus />
                    Add source
                    <IconChevronDown />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-72">
                <SourceChoices blocks={blocks} detailed onPick={onAdd} />
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export function GroupDetail({
    kind,
    sources,
    datasets,
    adder,
    picked,
    onPick,
    onMake,
    onSelect,
    action,
}: {
    kind: SourceGroupId;
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    adder: SourceAdder;
    picked: string[];
    onPick: (ids: string[]) => void;
    onMake: (sources: SourceSummary[]) => void;
    onSelect: (item: ItemRef) => void;
    action: ReactNode;
}) {
    const grouped = sources.filter((source) => groupOf(source.kind).id === kind);
    const table = grouped.length > 0 && (
        <SourceTable
            sources={grouped}
            selected={picked}
            onSelectedChange={onPick}
            onMake={onMake}
            onSelect={onSelect}
        />
    );
    if (kind !== "upload") {
        return (
            <div className={`${FILL} gap-6`}>
                {kind === "folder" ? (
                    <FoldersGroup sources={sources} datasets={datasets} action={action} />
                ) : kind === "lakehouse" ? (
                    <LakehouseGroup sources={sources} datasets={datasets} action={action} />
                ) : kind === "route" ? (
                    <RouteCallsGroup sources={sources} datasets={datasets} action={action} />
                ) : kind === "https" ? (
                    <HttpsGroup sources={sources} datasets={datasets} action={action} />
                ) : (
                    <ConnectedGroup
                        kind={kind}
                        sources={sources}
                        datasets={datasets}
                        action={action}
                    />
                )}
                {table}
            </div>
        );
    }
    const members = grouped;
    const ids = new Set(members.map((source) => source.id));
    const built = datasets.filter((dataset) =>
        dataset.sources.some((source) => ids.has(source.id)),
    );
    return (
        <div className={`${FILL} gap-6`}>
            <header className="flex items-start justify-between gap-6">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h2 className="text-2xl font-semibold">Uploads</h2>
                    <p className="text-muted-foreground">
                        Files copied into this install, stored once and shared by every model.
                    </p>
                </div>
                {action}
            </header>
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Files" value={count(members.length)} />
                <Stat label="Datasets" value={count(built.length)} />
                <Stat
                    label="Stored"
                    value={bytes(members.reduce((sum, source) => sum + source.size, 0))}
                />
            </div>
            <DropZone
                accept={DATA_FILE_TYPES}
                disabled={adder.pending !== null}
                title={adder.pending === "upload" ? "Uploading…" : "Drop a data file here"}
                activeTitle="Drop to upload"
                description={
                    members.length === 0
                        ? "CSV, TSV, JSON, JSON Lines or Parquet. Then make a dataset from it, or start from demo data under Add."
                        : "CSV, TSV, JSON, JSON Lines or Parquet. A file already uploaded is not stored twice."
                }
                inputLabel="Data file to upload"
                onFiles={adder.drop}
            />
            {table}
        </div>
    );
}
