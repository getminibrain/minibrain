import {
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "obp-ui";
import { useAnswerChecks } from "~/api/queries";
import type { components } from "~/api/schema";
import { FormRow } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { StatusText, type Tone } from "~/components/models/StatusText";
import { count } from "~/lib/format";

type CheckInfo = components["schemas"]["CheckInfo"];

const TONES: Record<CheckInfo["status"], Tone> = {
    ok: "success",
    warning: "warning",
    blocked: "destructive",
    off: "neutral",
    skipped: "neutral",
};

function FindingTable({ check }: { check: CheckInfo }) {
    const columns = check.columns ?? [];
    const table = check.table ?? [];
    if (table.length === 0) {
        return null;
    }
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        {columns.map((column) => (
                            <TableHead key={column}>{column}</TableHead>
                        ))}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {table.map((cells, index) => (
                        <TableRow key={`${index}:${cells[0]}`}>
                            {cells.map((cell, at) => (
                                <TableCell
                                    key={`${at}:${cell}`}
                                    className={
                                        at === 0 && columns[0] === "Field" ? "font-mono" : undefined
                                    }
                                >
                                    {cell}
                                </TableCell>
                            ))}
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}

function Finding({ check }: { check: CheckInfo }) {
    return (
        <li>
            <Collapsible defaultOpen={check.status === "warning"}>
                <CollapsibleTrigger className="flex min-h-8 items-center font-normal">
                    <StatusText tone={TONES[check.status]}>{check.title}</StatusText>
                </CollapsibleTrigger>
                <CollapsibleContent className="flex flex-col gap-2 pb-2 pl-5">
                    <p className="text-sm text-muted-foreground">{check.detail}</p>
                    <FindingTable check={check} />
                </CollapsibleContent>
            </Collapsible>
        </li>
    );
}

export function AnswerChecksRow({ slug, enabled }: { slug: string; enabled: boolean }) {
    const found = useAnswerChecks(slug, enabled);
    const checks = (found.data?.checks ?? []).filter((check) => check.status !== "skipped");
    if (!enabled || (found.isSuccess && checks.length === 0)) {
        return null;
    }
    const version = found.data?.dataset_version_number;
    return (
        <FormRow
            label="Expected answers"
            align="start"
            tip="The dataset's expected answers, checked against the answers this model gives: its schema and fields."
        >
            <div className="flex w-full min-w-0 flex-col gap-1">
                {found.data && (
                    <p className="text-sm text-muted-foreground tabular-nums">
                        {`${count(found.data.rows)} rows of data version ${version ?? "–"} checked.`}
                    </p>
                )}
                {found.isLoading && (
                    <SkeletonRows
                        label="Checking the answers"
                        rows={3}
                        columns={["dot", "fill"]}
                        className="divide-y-0"
                        rowClassName="py-1"
                    />
                )}
                <ErrorLine error={found.error} onRetry={found.refetch} />
                <ul className="flex flex-col">
                    {checks.map((check) => (
                        <Finding key={check.check} check={check} />
                    ))}
                </ul>
            </div>
        </FormRow>
    );
}
