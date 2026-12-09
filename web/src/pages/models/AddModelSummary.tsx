import { IconArchive, IconExternalLink, IconPlayerPlay, IconSchool } from "@tabler/icons-react";
import { Checkbox, Label } from "obp-ui";
import type { CatalogResponse, FitInfo, TrainFitInfo } from "~/api/client";
import { SummaryCard, SummaryFact, SummaryFacts, SummarySection } from "~/components/CreateLayout";
import { StatusText } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";
import type { SourcePlan } from "./BaseSource";
import type { DiskNeed } from "./BaseSummary";
import { licenceUseLabel } from "./DiscoverFilters";
import { DiskGauge, MemorySection } from "./ResourceGauges";
import type { BaseOption } from "./baseOptions";
import { trainable } from "./formats";
import { installTrainFit, trainNeed, trainText, usePoolFits } from "./runsHere";

function Amount({ value }: { value: string }) {
    return <span>{value}</span>;
}

function Requirements({
    fit,
    trainFit,
    servesOnly,
    storage,
}: {
    fit: FitInfo | null;
    trainFit: TrainFitInfo | null;
    servesOnly: boolean;
    storage: number | null;
}) {
    const need = trainNeed(trainFit);
    const train = servesOnly ? (
        "Can't be trained"
    ) : need ? (
        <Amount value={trainText(need)} />
    ) : (
        "Unknown"
    );
    return (
        <SummaryFacts>
            <SummaryFact icon={IconPlayerPlay} label="Run">
                {fit ? <Amount value={bytes(fit.needed_bytes)} /> : "Unknown"}
            </SummaryFact>
            <SummaryFact icon={IconSchool} label="Train">
                {train}
            </SummaryFact>
            <SummaryFact icon={IconArchive} label="Storage">
                {storage ? <Amount value={bytes(storage)} /> : "Unknown"}
            </SummaryFact>
        </SummaryFacts>
    );
}

export function ReadLink({ href }: { href: string }) {
    return (
        <a href={href} target="_blank" rel="noreferrer" className="text-primary hover:underline">
            Read it
            <IconExternalLink className="ml-0.5 inline size-3.5" />
        </a>
    );
}

export function licenceName(name: string): string {
    return /licen[cs]e|terms/i.test(name) ? name : `${name} licence`;
}

export function needsLicence(plan: SourcePlan): boolean {
    return plan.target.kind === "catalogue" && Boolean(plan.variant) && !plan.installedKey;
}

export function Licence({
    id,
    option,
    plan,
    accepted,
    onAccepted,
    error,
}: {
    id?: string;
    option: BaseOption | null;
    plan: SourcePlan;
    accepted: boolean;
    onAccepted: (accepted: boolean) => void;
    error?: string | null;
}) {
    const entry = plan.target.kind === "catalogue" ? plan.target.entry : option?.entry;
    if (!entry) {
        return null;
    }
    const use = `Commercial use: ${licenceUseLabel(entry.license_use).toLowerCase()}`;
    if (needsLicence(plan)) {
        if (plan.blocked) {
            return (
                <StatusText tone="warning" className="whitespace-normal">
                    {plan.blocked}
                </StatusText>
            );
        }
        return (
            <Label className="flex items-start gap-2 leading-snug font-normal">
                <Checkbox
                    id={id}
                    checked={accepted}
                    onCheckedChange={(value) => onAccepted(value === true)}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error && id ? `${id}-error` : undefined}
                    className="mt-px"
                />
                <span>
                    {`I accept the ${licenceName(entry.license_name)} for this install. `}
                    <ReadLink href={entry.license_url} />
                    <span className="mt-0.5 block text-muted-foreground">{use}</span>
                    {error && (
                        <span
                            id={id ? `${id}-error` : undefined}
                            className="mt-1 block text-destructive"
                        >
                            {error}
                        </span>
                    )}
                </span>
            </Label>
        );
    }
    return (
        <p className="leading-snug">
            {`${entry.license_name}, already accepted on this install. `}
            <ReadLink href={entry.license_url} />
            <span className="mt-0.5 block text-muted-foreground">{use}</span>
        </p>
    );
}

export function servesOnlyOf(option: BaseOption | null, plan: SourcePlan): boolean {
    const variant = plan.variant ?? option?.variant ?? null;
    const local = option?.kind === "local";
    const found = option ? undefined : plan.found;
    const trainFit = local ? null : (variant?.train_fit ?? found?.train_fit ?? null);
    return variant
        ? !trainable(variant)
        : Boolean(found?.quantized) || trainFit?.level === "unsupported";
}

export function AddModelSummary({
    option,
    plan,
    need,
    free,
    catalog,
}: {
    option: BaseOption | null;
    plan: SourcePlan;
    need: DiskNeed;
    free: number | null | undefined;
    catalog: CatalogResponse | undefined;
}) {
    const variant = plan.variant ?? option?.variant ?? null;
    const entry = plan.target.kind === "catalogue" ? plan.target.entry : (option?.entry ?? null);
    const found = option ? undefined : plan.found;
    const onDisk = need ? null : (variant?.size_bytes ?? option?.size ?? null);
    const local = option?.kind === "local";
    const homeFit = local ? null : (variant?.fit ?? found?.fit ?? null);
    const trainFit = local ? null : (variant?.train_fit ?? found?.train_fit ?? null);
    const servesOnly = servesOnlyOf(option, plan);
    const storage = need?.size ?? onDisk ?? (found?.size_bytes || null);
    const fits = usePoolFits(catalog, local ? null : entry?.id, local ? null : variant?.id);
    const pools =
        entry && variant && !local
            ? fits
            : catalog
              ? [{ name: catalog.pool, fit: homeFit, trainFit, checked: true }]
              : [];
    return (
        <SummaryCard>
            <SummarySection title="System requirements">
                <Requirements
                    fit={homeFit}
                    trainFit={installTrainFit(pools)}
                    servesOnly={servesOnly}
                    storage={storage}
                />
            </SummarySection>
            <MemorySection pools={pools} servesOnly={servesOnly} />
            <SummarySection title="Storage">
                <DiskGauge
                    need={need}
                    free={free}
                    total={catalog?.store_total_bytes}
                    onDisk={storage}
                    store={{
                        kind: catalog?.store_kind ?? "folder",
                        label: catalog?.store_label ?? "Coordinator disk",
                        stagingFree: catalog?.staging_free_bytes,
                    }}
                />
            </SummarySection>
        </SummaryCard>
    );
}
