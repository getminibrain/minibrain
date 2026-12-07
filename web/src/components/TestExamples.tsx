import { IconTrash } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import { Button, DataGrid, Link, Tooltip, TooltipContent, TooltipTrigger, useToast } from "obp-ui";
import { useState } from "react";
import { type FeedbackInfo, useRemoveTestExample, useTestExamples } from "~/api/feedbackQueries";
import { SectionError } from "~/components/ErrorState";
import { errorMessage } from "~/components/Section";
import { When } from "~/components/When";
import { feedbackHref } from "~/lib/feedback";
import { timeValue } from "~/lib/time";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";

function lastMessage(item: FeedbackInfo): string {
    return item.messages?.at(-1)?.content ?? item.input;
}

const COLUMNS: ColumnDef<FeedbackInfo, unknown>[] = [
    {
        id: "conversation",
        header: "Conversation",
        meta: {
            description:
                "The test example's last message, the one the model answers; it opens the example.",
        },
        enableHiding: false,
        accessorFn: (item) => lastMessage(item).toLowerCase(),
        cell: ({ row }) => (
            <Link
                href={feedbackHref(row.original.id)}
                className="block max-w-80 truncate font-semibold text-foreground"
            >
                {lastMessage(row.original)}
            </Link>
        ),
    },
    {
        id: "expected",
        header: "Expected answer",
        meta: { description: "The answer a person checked as right for it." },
        accessorFn: (item) => item.label?.toLowerCase(),
        sortUndefined: "last",
        cell: ({ row }) => <span className="block max-w-48 truncate">{row.original.label}</span>,
    },
    {
        id: "answer",
        header: "Model's answer",
        meta: {
            description:
                "What the model answered when the example was saved; Not sent when there was none.",
        },
        cell: ({ row }) => (
            <span className="block max-w-48 truncate">
                {row.original.output ?? <span className="text-muted-foreground">Not sent</span>}
            </span>
        ),
    },
    {
        id: "version",
        header: "Found on",
        meta: { description: "The version whose answer the example was saved from." },
        accessorFn: (item) => item.version ?? undefined,
        sortUndefined: "last",
        cell: ({ row }) => (
            <span className="tabular-nums">
                {row.original.version === null ? "–" : `v${row.original.version}`}
            </span>
        ),
    },
    {
        id: "saved",
        header: "Saved",
        meta: { description: "When the example was added to the golden set, and by whom." },
        accessorFn: (item) => timeValue(item.reviewed_at ?? item.created_at),
        sortUndefined: "last",
        cell: ({ row }) => (
            <span className="block max-w-56 truncate">
                <When value={row.original.reviewed_at ?? row.original.created_at} />
                {` by ${row.original.reviewed_by ?? "someone"}`}
            </span>
        ),
    },
];

export function TestExamples({ slug }: { slug: string }) {
    const router = useRouter();
    const toast = useToast();
    const examples = useTestExamples(slug);
    const remove = useRemoveTestExample(slug);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const ask = (item: FeedbackInfo) =>
        setConfirmation({
            title: "Remove this test example?",
            description: (
                <p>
                    It leaves the golden set. Versions already scored keep it in their score until
                    they are scored again.
                </p>
            ),
            confirmLabel: "Remove",
            destructive: true,
            run: () =>
                remove.mutateAsync(item.id).then(
                    () => toast({ title: "Test example removed", tone: "success" }),
                    (error) =>
                        toast({
                            title: "Not removed",
                            description: errorMessage(error),
                            tone: "destructive",
                        }),
                ),
        });
    return (
        <div className="flex flex-col gap-2">
            <DataGrid
                columns={COLUMNS}
                rows={examples.data ?? []}
                loading={examples.isLoading}
                loadingLabel="Loading examples"
                getRowId={(item) => String(item.id)}
                onOpen={(item) => router.history.push(feedbackHref(item.id))}
                rowLabel={(item) => `Test example ${lastMessage(item)}`}
                rowActions={(item) => (
                    <Tooltip>
                        <TooltipTrigger asChild>
                            <Button
                                variant="ghost"
                                size="icon"
                                aria-label={`Remove test example ${lastMessage(item)}`}
                                onClick={() => ask(item)}
                            >
                                <IconTrash aria-hidden="true" />
                            </Button>
                        </TooltipTrigger>
                        <TooltipContent>Remove</TooltipContent>
                    </Tooltip>
                )}
                empty={
                    examples.error ? (
                        <SectionError error={examples.error} retry={examples.refetch} />
                    ) : (
                        "No test examples yet. Add or import some, pick rows from the dataset, or use Save as test example on an answer in the Playground."
                    )
                }
            />
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </div>
    );
}
