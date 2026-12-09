import { IconArrowsExchange, IconDatabase, IconDatabaseOff, IconUpload } from "@tabler/icons-react";
import { Button, PickDialog, buttonVariants, cn } from "obp-ui";
import type { ReactNode } from "react";
import type { DatasetSummary } from "~/api/client";
import { useDatasetOptions } from "~/components/DatasetOptions";
import { DemoBadge } from "~/components/DemoBadge";
import { SkeletonText } from "~/components/Skeletons";
import { count } from "~/lib/format";
import { PickFrame, PickHeader, PickTile } from "./PickCard";

export const NO_DATA = "no-data";

export const DATASET_ID = "create-dataset";

export function heldOutOf(dataset: DatasetSummary | null): number | null {
    const counts = dataset?.dataset_version?.counts ?? dataset?.splits ?? null;
    return counts ? (counts.eval ?? 0) : null;
}

function rowsMeta(dataset: DatasetSummary): string | null {
    const sample = dataset.dataset_version?.sample;
    if (sample) {
        return `${count(sample.rows)} of ${count(sample.total)} rows sampled`;
    }
    return dataset.rows === null ? null : `${count(dataset.rows)} rows`;
}

function versionMeta(dataset: DatasetSummary): string {
    const number = dataset.dataset_version?.number;
    return number ? `v${number}` : "no version";
}

function datasetMeta(dataset: DatasetSummary): string {
    return [rowsMeta(dataset), versionMeta(dataset)].filter(Boolean).join(" · ");
}

function datasetFacts(dataset: DatasetSummary): string {
    const heldOut = heldOutOf(dataset);
    return [rowsMeta(dataset), versionMeta(dataset), heldOut ? `${count(heldOut)} held out` : null]
        .filter(Boolean)
        .join(" · ");
}

type Shown = {
    icon: ReactNode;
    title: ReactNode;
    badge?: ReactNode;
    facts: ReactNode;
    trigger: ReactNode;
    label: string;
    primary: boolean;
};

function shownFor(
    value: string | null,
    dataset: DatasetSummary | null,
    startEmpty: () => void,
): Shown {
    const choose = (
        <>
            <IconDatabase aria-hidden="true" />
            Choose a dataset
        </>
    );
    const change = (
        <>
            <IconArrowsExchange aria-hidden="true" />
            Change
        </>
    );
    if (value === NO_DATA) {
        return {
            icon: <IconDatabaseOff />,
            title: "No data yet",
            facts: "Add it later.",
            trigger: choose,
            label: "Choose a dataset",
            primary: false,
        };
    }
    if (dataset) {
        return {
            icon: <IconDatabase />,
            title: dataset.name,
            badge: <DemoBadge demo={dataset.demo} />,
            facts: datasetFacts(dataset),
            trigger: change,
            label: "Change dataset",
            primary: false,
        };
    }
    if (value) {
        return {
            icon: <IconDatabase />,
            title: value,
            facts: "Not on this install",
            trigger: change,
            label: "Change dataset",
            primary: false,
        };
    }
    return {
        icon: <IconDatabase />,
        title: "No dataset yet",
        facts: (
            <>
                Pick one, or start with{" "}
                <Button
                    type="button"
                    variant="link"
                    className="h-auto p-0 text-sm"
                    onClick={startEmpty}
                >
                    No data yet
                </Button>
                .
            </>
        ),
        trigger: choose,
        label: "Choose a dataset",
        primary: true,
    };
}

function focusPicker() {
    window.requestAnimationFrame(() => document.getElementById(DATASET_ID)?.focus());
}

export function DatasetBlock({
    value,
    dataset,
    datasets,
    loading,
    invalid,
    onChange,
    onUpload,
}: {
    value: string | null;
    dataset: DatasetSummary | null;
    datasets: DatasetSummary[];
    loading: boolean;
    invalid: boolean;
    onChange: (slug: string) => void;
    onUpload: () => void;
}) {
    const options = useDatasetOptions(datasets, (item) => ({
        meta: datasetMeta(item),
        disabled: Boolean(item.dataset_version?.too_few_rows),
        description: item.dataset_version?.too_few_rows ?? undefined,
    }));
    if (loading) {
        return (
            <PickFrame>
                <div className="px-3 py-3">
                    <SkeletonText label="Loading datasets" lines={2} />
                </div>
            </PickFrame>
        );
    }
    const startEmpty = () => {
        onChange(NO_DATA);
        focusPicker();
    };
    const shown = shownFor(value, dataset, startEmpty);
    return (
        <PickFrame label="Dataset">
            <PickHeader
                logo={<PickTile>{shown.icon}</PickTile>}
                title={shown.title}
                badge={shown.badge}
                facts={shown.facts}
                action={
                    <div className="flex shrink-0 items-center">
                        <PickDialog
                            id={DATASET_ID}
                            title="Choose a dataset"
                            ariaLabel={shown.label}
                            value={value}
                            invalid={invalid}
                            onChange={onChange}
                            empty="No dataset matches."
                            className={cn(
                                buttonVariants({ variant: shown.primary ? "default" : "outline" }),
                                "shrink-0",
                            )}
                            trigger={shown.trigger}
                            actions={(close) => (
                                <Button
                                    variant="outline"
                                    onClick={() => {
                                        close();
                                        onUpload();
                                    }}
                                >
                                    <IconUpload />
                                    Upload new
                                </Button>
                            )}
                            options={[
                                { value: NO_DATA, label: "No data yet", meta: "add it later" },
                                ...options,
                            ]}
                        />
                    </div>
                }
            />
        </PickFrame>
    );
}
