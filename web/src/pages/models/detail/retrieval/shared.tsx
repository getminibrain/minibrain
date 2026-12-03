import {
    IconBucket,
    IconFolder,
    IconTable,
    IconUpload,
    IconUsers,
    IconWorld,
    type TablerIcon,
} from "@tabler/icons-react";
import { useQueryClient } from "@tanstack/react-query";
import { Badge } from "obp-ui";
import { type IndexInfo, type IndexSourceInfo, indexKeys } from "~/api/indexQueries";

export type SourceKind = IndexSourceInfo["kind"];

export const KIND_LABELS: Record<SourceKind, string> = {
    files: "Uploaded files",
    folder: "Server folder",
    bucket: "Object storage",
    table: "Table",
};

export const KIND_ICONS: Record<SourceKind, TablerIcon> = {
    files: IconUpload,
    folder: IconFolder,
    bucket: IconBucket,
    table: IconTable,
};

export function Readers({ labels }: { labels: string[] }) {
    if (labels.length === 0) {
        return (
            <span className="flex items-center gap-1.5 text-muted-foreground">
                <IconWorld aria-hidden="true" className="size-4 shrink-0" />
                Everyone
            </span>
        );
    }
    return (
        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
            <IconUsers aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            {labels.map((label) => (
                <Badge key={label} variant="outline">
                    {label}
                </Badge>
            ))}
        </span>
    );
}

export function useIndexChange(slug: string) {
    const client = useQueryClient();
    return async (index: IndexInfo) => {
        client.setQueryData(indexKeys.index(slug), index);
        await client.invalidateQueries({ queryKey: indexKeys.documents(slug) });
        await client.invalidateQueries({ queryKey: ["jobs"] });
    };
}

export function downloadsEmbedder(index: IndexInfo, admin: boolean): boolean {
    return admin && index.embedder.state === "missing" && Boolean(index.embedder.license_name);
}
