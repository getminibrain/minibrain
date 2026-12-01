import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    useToast,
} from "obp-ui";
import { useEffect, useState } from "react";
import { type ModelRow, type VersionInfo, api, succeed } from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { UndeployChoice } from "~/components/models/UndeployChoice";
import { isDeployed } from "./header";
import { versionLabel } from "./makeLive";

export function isLiveVersion(row: ModelRow, version: Pick<VersionInfo, "number">): boolean {
    return isDeployed(row) && row.current_version === version.number;
}

function deleteVersion(row: ModelRow, version: VersionInfo) {
    return succeed(
        api.DELETE("/api/models/{name}/versions/{number}", {
            params: {
                path: { name: row.key, number: version.number },
                query: { cancel_jobs: true, undeploy: isLiveVersion(row, version) },
            },
        }),
    );
}

function subject(versions: VersionInfo[]): string {
    return versions.length === 1 ? `v${versions[0].number}` : `${versions.length} versions`;
}

export function DeleteVersionsDialog({
    row,
    doomed,
    note,
    onOpenChange,
    onDeleted,
}: {
    row: ModelRow;
    doomed: VersionInfo[] | null;
    note?: string;
    onOpenChange: (open: boolean) => void;
    onDeleted: (numbers: number[]) => void;
}) {
    const client = useQueryClient();
    const toast = useToast();
    const [undeploy, setUndeploy] = useState(false);
    const picked = doomed ?? [];
    const live = picked.some((version) => isLiveVersion(row, version));
    const named = subject(picked);
    const start = useMutation({
        mutationFn: () => Promise.all(picked.map((version) => deleteVersion(row, version))),
        onSuccess: async () => {
            await client.invalidateQueries();
            toast(
                live
                    ? {
                          title: `Deleting ${named}`,
                          description: `${row.name} is stopping; ${picked.length === 1 ? "it goes" : "they go"} once no engine serves ${row.key}.`,
                          tone: "success",
                      }
                    : { title: `Deleted ${named}`, tone: "success" },
            );
            onOpenChange(false);
            onDeleted(picked.map((version) => version.number));
        },
    });
    const { reset } = start;
    useEffect(() => {
        if (doomed) {
            setUndeploy(false);
            reset();
        }
    }, [doomed, reset]);
    const routes = picked.map((version) => `${row.key}@${version.number}`).join(", ");
    return (
        <Dialog open={doomed !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>
                        {picked.length === 1
                            ? `Delete ${versionLabel(picked[0])} of ${row.name}?`
                            : `Delete ${picked.length} versions of ${row.name}?`}
                    </DialogTitle>
                    <DialogDescription>
                        {`${routes} ${picked.length === 1 ? "stops" : "stop"} answering. Versions go with their adapters, exports, scores and cards, and their running jobs are cancelled. Their jobs and request logs stay as history. This cannot be undone.${note ? ` ${note}` : ""}`}
                    </DialogDescription>
                </DialogHeader>
                {live && (
                    <UndeployChoice
                        stopping={[{ name: row.name, api: row.key }]}
                        checked={undeploy}
                        onCheckedChange={setUndeploy}
                    />
                )}
                <ErrorLine error={start.error} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant="destructive"
                        disabled={live && !undeploy}
                        loading={start.isPending}
                        onClick={() => start.mutate()}
                    >
                        {`${live ? "Undeploy and delete" : "Delete"} ${named}`}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
