import { IconRefresh } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import { Button, DataGrid, Link } from "obp-ui";
import { useState } from "react";
import { type RebaseInfo, rebaseHref, useRebases } from "~/api/rebaseQueries";
import { SectionError } from "~/components/ErrorState";
import { PageHeader } from "~/components/PageHeader";
import { Page } from "~/components/Section";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { modelPageHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { RebaseDialog } from "./RebaseDialog";
import { RebaseSummary } from "./rebaseCells";

const COLUMNS: ColumnDef<RebaseInfo, unknown>[] = [
    {
        id: "id",
        header: "Rebase",
        meta: { description: "The rebase's number; it opens the rebase's page." },
        accessorFn: (rebase) => rebase.id,
        cell: ({ row }) => (
            <Link href={rebaseHref(row.original.id)} className="tabular-nums hover:underline">
                {`Rebase #${row.original.id}`}
            </Link>
        ),
    },
    {
        id: "base",
        header: "New base",
        meta: { description: "The base model the custom models are rebuilt on." },
        accessorFn: (rebase) => rebase.base_name.toLowerCase(),
        cell: ({ row }) => (
            <Link href={modelPageHref(row.original.base_model)} className="hover:underline">
                {row.original.base_name}
            </Link>
        ),
    },
    {
        id: "status",
        header: "Status",
        meta: {
            description:
                "How far the rebuilds are, or how many rebuilt versions pass the deploy rule and can go live.",
        },
        enableSorting: false,
        cell: ({ row }) => <RebaseSummary rebase={row.original} />,
    },
    {
        id: "models",
        header: "Models",
        meta: { description: "Custom models the rebase covers, skipped ones included." },
        accessorFn: (rebase) => rebase.counts.models,
        cell: ({ row }) => <span className="tabular-nums">{row.original.counts.models}</span>,
    },
    {
        id: "live",
        header: "Live",
        meta: { description: "Rebuilt versions made live so far." },
        accessorFn: (rebase) => rebase.counts.live,
        cell: ({ row }) => <span className="tabular-nums">{row.original.counts.live}</span>,
    },
    {
        id: "skipped",
        header: "Skipped",
        meta: {
            description: "Models left as they are, each with its reason on the rebase's page.",
        },
        accessorFn: (rebase) => rebase.counts.skipped,
        cell: ({ row }) => <span className="tabular-nums">{row.original.counts.skipped}</span>,
    },
    {
        id: "by",
        header: "Started by",
        meta: { description: "Who started the rebase." },
        accessorFn: (rebase) => rebase.created_by,
    },
    {
        id: "started",
        header: "Started",
        meta: { description: "When the rebase started." },
        accessorFn: (rebase) => rebase.created_at,
        cell: ({ row }) => <When value={row.original.created_at} />,
    },
];

export function RebaseList({ base, empty }: { base: string | null; empty: string }) {
    const router = useRouter();
    const rebases = useRebases(base);
    if (rebases.error) {
        return <SectionError error={rebases.error} retry={rebases.refetch} />;
    }
    return (
        <DataGrid
            columns={COLUMNS}
            rows={rebases.data ?? []}
            loading={rebases.isLoading}
            loadingLabel="Loading rebases"
            getRowId={(rebase) => String(rebase.id)}
            rowLabel={(rebase) => `Rebase #${rebase.id}`}
            onOpen={(rebase) => router.history.push(rebaseHref(rebase.id))}
            initialSort={[{ id: "id", desc: true }]}
            empty={<span className="text-muted-foreground">{empty}</span>}
        />
    );
}

export function RebasesPage() {
    const can = useCan();
    const [starting, setStarting] = useState(false);
    return (
        <Page wide>
            <PageHeader
                title="Rebases"
                crumbs={[{ label: "Models", href: modelsHref() }, { label: "Rebases" }]}
                caption="Models rebuilt on a newer base, each compared with the version it was rebuilt from."
                actions={
                    can.build && (
                        <Button onClick={() => setStarting(true)}>
                            <IconRefresh />
                            Rebase models
                        </Button>
                    )
                }
            />
            <RebaseList base={null} empty="No rebases yet." />
            <RebaseDialog open={starting} onOpenChange={setStarting} />
        </Page>
    );
}
