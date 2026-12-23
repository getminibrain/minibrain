import { IconServer } from "@tabler/icons-react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "obp-ui";
import type { JobWait, PoolWait, WaitLine } from "~/api/client";
import { PoolLink } from "~/components/PoolLink";
import { PanelSection } from "~/components/Section";
import { StatusText, type Tone } from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { bytes } from "~/lib/time";

const TONES: Record<PoolWait["state"], Tone> = {
    next: "success",
    waits: "neutral",
    short: "warning",
    closed: "warning",
    offline: "warning",
};

export function WaitLineText({ line }: { line: WaitLine }) {
    return (
        <span className="tabular-nums">
            {line.before}
            {line.pool && <PoolLink name={line.pool} />}
            {line.after}
        </span>
    );
}

function Bytes({ value }: { value: number | null | undefined }) {
    return <>{value === null || value === undefined ? "–" : bytes(value)}</>;
}

function PoolRow({ row }: { row: PoolWait }) {
    return (
        <TableRow>
            <TableCell className="pl-panel">
                <PoolLink name={row.pool} />
            </TableCell>
            <TableCell className="text-right">{count(row.machines)}</TableCell>
            <TableCell className="text-right">
                <Bytes value={row.free_bytes} />
            </TableCell>
            <TableCell className="text-right">
                <Bytes value={row.needs_bytes} />
            </TableCell>
            <TableCell className="text-right">{count(row.ahead)}</TableCell>
            <TableCell className="pr-panel whitespace-normal">
                <StatusText
                    tone={TONES[row.state]}
                    waiting={row.state === "waits"}
                    className="whitespace-normal"
                >
                    {row.reason}
                </StatusText>
            </TableCell>
        </TableRow>
    );
}

export function WaitSection({ wait }: { wait: JobWait }) {
    return (
        <PanelSection
            icon={IconServer}
            title="Where it can start"
            description={
                wait.automatic ? (
                    "Any pool"
                ) : wait.pools[0] ? (
                    <>
                        {"Pinned to "}
                        <PoolLink name={wait.pools[0].pool} />
                    </>
                ) : (
                    "Pinned to one pool"
                )
            }
            tip="Free GPU memory is on the roomiest GPU of the pool's online machines, beside live models and running jobs. The job needs the memory of its smallest workable plan."
            flush
        >
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead className="pl-panel">Pool</TableHead>
                        <TableHead className="text-right">Machines online</TableHead>
                        <TableHead className="text-right">Free GPU memory</TableHead>
                        <TableHead className="text-right">Job needs</TableHead>
                        <TableHead className="text-right">Jobs ahead</TableHead>
                        <TableHead className="pr-panel">Why</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {wait.pools.map((row) => (
                        <PoolRow key={row.pool} row={row} />
                    ))}
                </TableBody>
            </Table>
        </PanelSection>
    );
}
