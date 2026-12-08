import { IconDownload } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { Button, useToast } from "obp-ui";
import { type ModelRow, api, unwrap } from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { plural } from "~/lib/format";

function missingText(missing: ModelRow[]): string {
    return missing.length === 1
        ? `${missing[0].name} has missing files`
        : `${missing.length} base models have missing files`;
}

export function MissingBases({
    rows,
    refresh,
}: {
    rows: ModelRow[];
    refresh: () => Promise<unknown>;
}) {
    const can = useCan();
    const toast = useToast();
    const missing = rows.filter((row) => row.kind === "base" && row.health?.state === "missing");
    const download = useMutation({
        mutationFn: () => unwrap(api.POST("/api/models/download-missing")),
        onSuccess: async (found) => {
            await refresh();
            if (found.started.length > 0) {
                toast({
                    title: `Downloading ${plural(found.started.length, "base model")} again`,
                    tone: "success",
                });
            }
        },
    });
    if (missing.length === 0) {
        return null;
    }
    const skipped = download.data?.skipped ?? [];
    return (
        <div className="flex flex-col gap-1 rounded-md border border-warning/40 px-3 py-2">
            <div className="flex flex-wrap items-center gap-3">
                <StatusText tone="warning">{missingText(missing)}</StatusText>
                {can.admin && (
                    <Button
                        variant="outline"
                        size="sm"
                        className="ml-auto"
                        loading={download.isPending}
                        onClick={() => download.mutate()}
                    >
                        <IconDownload aria-hidden="true" />
                        Download missing
                    </Button>
                )}
            </div>
            {skipped.map((item) => (
                <p key={item.key} className="text-sm text-muted-foreground">
                    {`${item.name}: ${item.reason}`}
                </p>
            ))}
            <ErrorLine error={download.error} />
        </div>
    );
}
