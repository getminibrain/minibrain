import { useRouter } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import { Button, CheckboxSelect, DataGrid, SearchInput } from "obp-ui";
import type { JobInfo } from "~/api/client";
import { type JobSortKey, NEWEST_JOBS, useJobFacets, useJobList } from "~/api/jobQueries";
import { isActiveJob } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { JobToolbar, useJobSelection } from "~/components/JobSelection";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, Page } from "~/components/Section";
import { JOB_STATUSES, jobStatusLabel } from "~/components/StatusBadge";
import { JOB_KINDS, kindGroup } from "~/lib/jobs";
import { splitList, useListSearch } from "~/lib/listSearch";
import { SORT_KEYS, sortFrom, sortSearch, sortingOf } from "~/lib/listSort";
import { JOBS_PATH, jobHref } from "~/lib/modelLinks";
import {
    ATTEMPT_COLUMN,
    DURATION_COLUMN,
    ID_COLUMN,
    OWNER_COLUMN,
    POOL_COLUMN,
    STARTED_COLUMN,
    STATUS_COLUMN,
    jobName,
    jobRowLabel,
} from "./jobCells";

const KEYS = ["kind", "status", "q", ...SORT_KEYS] as const;
const SORTS: JobSortKey[] = ["id", "kind", "model", "status", "pool", "started", "duration"];

const COLUMNS: ColumnDef<JobInfo, unknown>[] = [
    ID_COLUMN,
    {
        id: "kind",
        header: "Kind",
        accessorFn: jobName,
        cell: ({ row }) => <span className="tabular-nums">{jobName(row.original)}</span>,
    },
    OWNER_COLUMN,
    STATUS_COLUMN,
    POOL_COLUMN,
    STARTED_COLUMN,
    DURATION_COLUMN,
    ATTEMPT_COLUMN,
];

function kindOptions(chosen: string[], counts: Record<string, number>) {
    return JOB_KINDS.filter((kind) => (counts[kind] ?? 0) > 0 || chosen.includes(kind)).map(
        (kind) => ({ value: kind, label: kindGroup(kind), count: counts[kind] ?? 0 }),
    );
}

function Queue() {
    const { search, update } = useListSearch(JOBS_PATH, KEYS);
    const router = useRouter();
    const sort = sortFrom(SORTS, NEWEST_JOBS, search);
    const kinds = splitList(search.kind).filter((kind) => JOB_KINDS.includes(kind));
    const statuses = splitList(search.status);
    const filter = {
        kind: kinds,
        status: statuses,
        q: search.q,
        sort,
    };
    const jobs = useJobList(filter);
    const facets = useJobFacets(filter, jobs.rows.some(isActiveJob));
    const filtering = kinds.length > 0 || statuses.length > 0 || Boolean(search.q);
    const selection = useJobSelection(jobs.rows, [search.kind, search.status, search.q].join("\n"));
    const statusOptions = JOB_STATUSES.map((status) => ({
        value: status,
        label: jobStatusLabel(status),
        count: facets.data?.statuses[status] ?? 0,
    }));
    const kindChoices = kindOptions(kinds, facets.data?.kinds ?? {});
    const clear = () => update({ kind: "", status: "", q: "" });
    return (
        <>
            <JobToolbar selection={selection}>
                <SearchInput
                    aria-label="Search jobs"
                    placeholder="Search by model or job ID"
                    value={search.q ?? ""}
                    onValueChange={(q) => update({ q })}
                    className="w-full min-w-48 max-w-xs flex-1"
                />
                <CheckboxSelect
                    label="Kind"
                    allLabel="Any kind"
                    noun="kinds"
                    options={kindChoices}
                    value={kinds}
                    onValueChange={(next) => update({ kind: next.join(",") })}
                />
                <CheckboxSelect
                    label="Status"
                    allLabel="Any status"
                    noun="statuses"
                    options={statusOptions}
                    value={statuses}
                    onValueChange={(next) => update({ status: next.join(",") })}
                />
                {filtering && (
                    <Button variant="ghost" onClick={clear}>
                        Clear filters
                    </Button>
                )}
            </JobToolbar>
            {jobs.rows.length > 0 && <ErrorLine error={jobs.error} onRetry={jobs.retry} />}
            <DataGrid
                columns={COLUMNS}
                rows={jobs.rows}
                getRowId={(job) => String(job.id)}
                loading={jobs.isLoading}
                loadingLabel="Loading jobs"
                storageKey="minibrain.jobs.queue"
                columnPicker
                hiddenColumns={["attempt"]}
                sorting={sortingOf(sort)}
                onSortingChange={(next) => update(sortSearch(next, NEWEST_JOBS))}
                hasMore={jobs.hasMore}
                loadingMore={jobs.loadingMore}
                onLoadMore={jobs.loadMore}
                total={jobs.total}
                onOpen={(job) => router.history.push(jobHref(job))}
                {...selection.grid}
                rowLabel={jobRowLabel}
                empty={
                    jobs.error ? (
                        <SectionError error={jobs.error} retry={jobs.retry} />
                    ) : filtering ? (
                        <div className="flex flex-wrap items-center gap-2">
                            <p className="text-muted-foreground">No jobs match these filters.</p>
                            <Button variant="outline" onClick={clear}>
                                Clear filters
                            </Button>
                        </div>
                    ) : (
                        <p className="text-muted-foreground">No jobs yet.</p>
                    )
                }
                minWidth="min-w-[760px]"
            />
        </>
    );
}

export function JobsPage() {
    return (
        <Page wide>
            <PageHeader
                title="Jobs"
                caption="Every job on this install: training, scoring, judging, downloads and imports."
            />
            <Queue />
        </Page>
    );
}
