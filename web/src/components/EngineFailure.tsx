import { IconLogs, IconRotate } from "@tabler/icons-react";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    type LogEntry,
    LogViewer,
    cn,
    useToast,
} from "obp-ui";
import { useState } from "react";
import {
    type EngineFailure,
    type EngineLogLine,
    useEngineLog,
    useRestartEngine,
} from "~/api/engineQueries";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SkeletonText } from "~/components/Skeletons";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";

function logEntries(lines: EngineLogLine[]): LogEntry[] {
    return lines.map((line, index) => ({
        id: index,
        level: line.level,
        source: "engine",
        message: line.message,
        time: line.at ? Date.parse(line.at) : undefined,
        detail: line.detail ?? undefined,
    }));
}

function exitText(code: number | null | undefined): string | null {
    if (code === null || code === undefined) {
        return null;
    }
    return code < 0 ? `Stopped by signal ${-code}` : `Exit code ${code}`;
}

export function EngineLogDialog({
    failure,
    open,
    onOpenChange,
}: {
    failure: EngineFailure;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const log = useEngineLog(failure.engine_id, open);
    const found = log.data;
    const partial = found !== undefined && !found.complete;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-5xl">
                <DialogHeader>
                    <DialogTitle>Engine log</DialogTitle>
                    <DialogDescription>
                        <span className="font-mono">{failure.base_model}</span>
                        {" on "}
                        <PoolLink name={failure.pool} machine={failure.host} />
                        {partial &&
                            `. Only its last lines reached the coordinator; the whole log stays on ${failure.host}.`}
                    </DialogDescription>
                </DialogHeader>
                <ErrorLine error={log.error} onRetry={log.refetch} />
                <LogViewer
                    entries={logEntries(found?.lines ?? [])}
                    fileName={`engine-${failure.engine_id}.log`}
                    label={`Log of the engine for ${failure.base_model} on ${failure.host}`}
                    empty={
                        log.isLoading ? (
                            <SkeletonText label="Loading the log" lines={8} className="font-mono" />
                        ) : (
                            "The engine printed nothing."
                        )
                    }
                    maxHeight="32rem"
                />
            </DialogContent>
        </Dialog>
    );
}

export function EngineLogButton({
    failure,
    size = "sm",
    label = "View engine log",
}: {
    failure: EngineFailure;
    size?: "sm" | "default";
    label?: string;
}) {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button variant="outline" size={size} onClick={() => setOpen(true)}>
                <IconLogs />
                {label}
            </Button>
            <EngineLogDialog failure={failure} open={open} onOpenChange={setOpen} />
        </>
    );
}

export function RetryEngineButton({
    failure,
    size = "sm",
}: {
    failure: EngineFailure;
    size?: "sm" | "default";
}) {
    const can = useCan();
    const toast = useToast();
    const restart = useRestartEngine();
    if (!failure.restartable || !can.build) {
        return null;
    }
    const retry = () =>
        restart.mutateAsync(failure.engine_id).then(
            (done) => toast({ title: done.message, tone: "success" }),
            (error) =>
                toast({
                    title: "The engine was not restarted",
                    description: errorMessage(error),
                    tone: "destructive",
                }),
        );
    return (
        <Button variant="outline" size={size} loading={restart.isPending} onClick={retry}>
            <IconRotate />
            Retry
        </Button>
    );
}

export function EngineFailureActions({
    failure,
    size = "sm",
}: {
    failure: EngineFailure;
    size?: "sm" | "default";
}) {
    return (
        <span className="flex flex-wrap items-center gap-2">
            <EngineLogButton failure={failure} size={size} />
            <RetryEngineButton failure={failure} size={size} />
        </span>
    );
}

export function EngineFailureReason({
    failure,
    className,
}: {
    failure: EngineFailure;
    className?: string;
}) {
    return (
        <span className={cn("flex min-w-0 items-baseline gap-2", className)}>
            <StatusText tone="destructive" className="shrink-0 font-medium">
                {failure.label}
            </StatusText>
            <span className="min-w-0 truncate" title={failure.text}>
                {failure.text}
            </span>
        </span>
    );
}

export function EngineFailureDetail({
    failure,
    summary = true,
}: {
    failure: EngineFailure;
    summary?: boolean;
}) {
    const lines = failure.tail ?? [];
    const exit = exitText(failure.exit_code);
    return (
        <div className="flex min-w-0 flex-col gap-3">
            {summary && (
                <>
                    <div className="flex min-w-0 flex-col gap-1">
                        <StatusText tone="destructive" className="font-medium">
                            {failure.label}
                        </StatusText>
                        <p className="break-words">{failure.text}</p>
                        {exit && (
                            <p className="text-sm text-muted-foreground tabular-nums">{exit}</p>
                        )}
                    </div>
                    <p className="text-muted-foreground">{failure.advice}</p>
                </>
            )}
            {lines.length > 0 && (
                <LogViewer
                    entries={logEntries(lines)}
                    fileName={`engine-${failure.engine_id}-last-lines.log`}
                    label={`Last lines of the engine for ${failure.base_model}`}
                    maxHeight="14rem"
                />
            )}
            <EngineFailureActions failure={failure} />
        </div>
    );
}
