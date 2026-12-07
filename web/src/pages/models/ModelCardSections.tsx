import {
    IconAlertTriangle,
    IconCube,
    IconFingerprint,
    IconShieldCheck,
    IconTarget,
    IconUser,
} from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import { Badge, Button, DataGrid, InfoTip, Link } from "obp-ui";
import { useState } from "react";
import { Facts } from "~/components/Facts";
import { PanelSection } from "~/components/Section";
import { auditHref } from "~/lib/audit";
import { count } from "~/lib/format";
import { modelPageHref } from "~/lib/modelLinks";
import {
    Hash,
    HashText,
    type ModelCard,
    Mono,
    Muted,
    NONE,
    NO_DATA,
    type Schemas,
    type Variant,
    when,
} from "./card/parts";
import { LabelChips, ShowAll, useFolded } from "./cardLists";

type CardEvent = Schemas["CardEvent"];

export const CARD_CONTENTS = [
    { id: "purpose", label: "Purpose" },
    { id: "use", label: "Intended use and owner" },
    { id: "base-model", label: "Base model" },
    { id: "training-data", label: "Training data" },
    { id: "training", label: "Training" },
    { id: "evaluation", label: "Evaluation" },
    { id: "limits", label: "Limits" },
    { id: "deployments", label: "Approvals and deployments" },
    { id: "integrity", label: "Integrity" },
];

const STATES: Record<string, { variant: Variant; label: string }> = {
    live: { variant: "success", label: "Live" },
    ready_to_deploy: { variant: "approval", label: "Ready to deploy" },
    not_deployed: { variant: "neutral", label: "Not deployed" },
    training: { variant: "info", label: "Training" },
    scoring: { variant: "info", label: "Scoring" },
    failed: { variant: "destructive", label: "Failed" },
    deleting: { variant: "neutral", label: "Deleting" },
};

export function CardState({ state }: { state: string }) {
    const badge = STATES[state] ?? { variant: "neutral", label: state };
    return <Badge variant={badge.variant}>{badge.label}</Badge>;
}

const USE_GROUPS: Record<string, { variant: Variant; label: string }> = {
    commercial: { variant: "success", label: "Commercial use allowed" },
    restricted: { variant: "warning", label: "Commercial use with conditions" },
    "non-commercial": { variant: "destructive", label: "Non-commercial only" },
    unknown: { variant: "neutral", label: "Not known" },
};

const EVENT_BADGES: Record<string, { variant: Variant; label: string }> = {
    deployed: { variant: "success", label: "Deployed" },
    replaced: { variant: "neutral", label: "Replaced" },
    undeployed: { variant: "neutral", label: "Undeployed" },
};

export function PurposeSection({ card }: { card: ModelCard }) {
    const purpose = card.purpose;
    return (
        <PanelSection
            anchor="purpose"
            icon={IconTarget}
            title="Purpose"
            description="What the model is for."
        >
            <Facts
                items={[
                    ["Description", purpose.description || "No description."],
                    ["Task", purpose.task.charAt(0).toUpperCase() + purpose.task.slice(1)],
                    [
                        purpose.labels.length > 1
                            ? `Labels (${count(purpose.labels.length)})`
                            : "Labels",
                        purpose.labels.length > 0 ? (
                            <LabelChips key="labels" labels={purpose.labels} />
                        ) : (
                            <span key="labels" className="text-muted-foreground">
                                {NO_DATA}
                            </span>
                        ),
                    ],
                ]}
            />
        </PanelSection>
    );
}

export function UseSection({ card, onEdit }: { card: ModelCard; onEdit?: () => void }) {
    return (
        <PanelSection
            anchor="use"
            icon={IconUser}
            title="Intended use and owner"
            description="Written by people; stored with this version and audited on every change."
            actions={
                onEdit && (
                    <Button variant="outline" onClick={onEdit}>
                        Edit
                    </Button>
                )
            }
        >
            <Facts
                items={[
                    [
                        "Intended use",
                        card.use.intended_use ? (
                            <span key="use" className="whitespace-pre-line">
                                {card.use.intended_use}
                            </span>
                        ) : (
                            <span key="use" className="text-muted-foreground">
                                Not written yet
                            </span>
                        ),
                    ],
                    ["Owner", card.use.owner],
                ]}
            />
        </PanelSection>
    );
}

function LicenceUse({ group }: { group: string }) {
    const badge = USE_GROUPS[group] ?? USE_GROUPS.unknown;
    return <Badge variant={badge.variant}>{badge.label}</Badge>;
}

export function BaseSection({ card }: { card: ModelCard }) {
    const base = card.base_model;
    const hashNote = base.content_hash_recorded
        ? "Recorded when training started; the adapter only loads on these files."
        : "From the base model's current files; a prompt-only version records no hash.";
    return (
        <PanelSection
            anchor="base-model"
            icon={IconCube}
            title="Base model"
            description="The weights this version runs on."
        >
            <Facts
                items={[
                    [
                        "Name",
                        <Link
                            key="name"
                            href={modelPageHref(base.key)}
                            className="text-primary hover:underline"
                        >
                            {base.name}
                        </Link>,
                    ],
                    ["Publisher", base.publisher ?? NONE],
                    ["Repository", base.repo ? <Mono key="repo">{base.repo}</Mono> : NONE],
                    [
                        "Revision",
                        base.revision ? <HashText key="rev">{base.revision}</HashText> : NONE,
                    ],
                    [
                        "Content hash",
                        <span key="hash" className="inline-flex flex-wrap items-center gap-1">
                            <Hash value={base.content_hash} label="content hash" />
                            {base.content_hash && (
                                <InfoTip label="About this hash">{hashNote}</InfoTip>
                            )}
                        </span>,
                    ],
                    ["Licence", base.licence_name ?? base.licence ?? NONE],
                    ["Commercial use", <LicenceUse key="use" group={base.licence_use} />],
                    [
                        "Licence accepted",
                        base.licence_accepted_by
                            ? `${base.licence_accepted_by}, ${when(base.licence_accepted_at)}`
                            : NONE,
                    ],
                ]}
            />
        </PanelSection>
    );
}

const LONG_LIMIT = 12;

function LimitLine({ limit }: { limit: ModelCard["limits"]["derived"][number] }) {
    const [open, setOpen] = useState(false);
    const labels = limit.labels ?? [];
    const long = labels.length > LONG_LIMIT;
    return (
        <li>
            <span className={long && !open ? "line-clamp-2" : undefined}>{limit.text}</span>
            {long && <ShowAll open={open} total={labels.length} onToggle={() => setOpen(!open)} />}
        </li>
    );
}

export function LimitsSection({ card, onEdit }: { card: ModelCard; onEdit?: () => void }) {
    const derived = card.limits.derived;
    return (
        <PanelSection
            anchor="limits"
            icon={IconAlertTriangle}
            title="Limits"
            description="Facts read from the data and scores, then what people know beyond them."
            actions={
                onEdit && (
                    <Button variant="outline" onClick={onEdit}>
                        Edit known limits
                    </Button>
                )
            }
        >
            <div className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                    <h3 className="font-semibold">From the data and scores</h3>
                    {derived.length === 0 ? (
                        <Muted>None found.</Muted>
                    ) : (
                        <ul className="flex list-disc flex-col gap-1 pl-5">
                            {derived.map((limit) => (
                                <LimitLine key={limit.kind} limit={limit} />
                            ))}
                        </ul>
                    )}
                </div>
                <div className="flex flex-col gap-1.5">
                    <h3 className="font-semibold">Known limits</h3>
                    {card.limits.known_limits ? (
                        <p className="whitespace-pre-line">{card.limits.known_limits}</p>
                    ) : (
                        <Muted>None written.</Muted>
                    )}
                </div>
            </div>
        </PanelSection>
    );
}

const EVENT_COLUMNS: ColumnDef<CardEvent, unknown>[] = [
    {
        header: "When",
        meta: { description: "When the change was recorded." },
        id: "at",
        accessorFn: (event) => Date.parse(event.at),
        cell: (info) => <span className="tabular-nums">{when(info.row.original.at)}</span>,
    },
    {
        header: "Who",
        meta: { description: "Who made the change, as the audit log records it." },
        accessorKey: "actor",
    },
    {
        header: "Event",
        meta: {
            description:
                "Whether the version was deployed, replaced by another version or undeployed, and what changed.",
        },
        accessorKey: "summary",
        cell: ({ row }) => {
            const badge = EVENT_BADGES[row.original.kind] ?? EVENT_BADGES.replaced;
            return (
                <span className="flex flex-wrap items-center gap-2">
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                    {row.original.summary}
                </span>
            );
        },
    },
    {
        header: "Audit event",
        meta: {
            description:
                "The audit log entry that records the change; it opens in Settings › Audit log.",
        },
        accessorKey: "audit_id",
        cell: ({ row }) => (
            <Link
                href={auditHref({ event: String(row.original.audit_id) })}
                className="font-mono text-primary hover:underline"
            >
                {`#${row.original.audit_id}`}
            </Link>
        ),
    },
];

function approvalText(card: ModelCard): string {
    const approvals = card.approvals;
    if (approvals.length === 0) {
        return "Not deployed: the audit log records no deployment of this version.";
    }
    const last = approvals[approvals.length - 1];
    const times = approvals.length === 1 ? "" : `, ${approvals.length} times in all`;
    return `Put live by ${last.actor} on ${when(last.at)}${times}.`;
}

export function ApprovalsSection({ card }: { card: ModelCard }) {
    const folded = useFolded(card.deployments, "end");
    return (
        <PanelSection
            anchor="deployments"
            icon={IconShieldCheck}
            title="Approvals and deployments"
            description={approvalText(card)}
            bare
        >
            <DataGrid
                columns={EVENT_COLUMNS}
                rows={folded.rows}
                getRowId={(event) => String(event.audit_id)}
                empty="No deployment changes recorded in the audit log."
            />
            {folded.toggle}
        </PanelSection>
    );
}

export function IntegritySection({ sha256, form }: { sha256: string; form: string | undefined }) {
    return (
        <PanelSection
            anchor="integrity"
            icon={IconFingerprint}
            title="Integrity"
            description="The Markdown and JSON downloads carry this digest, so a reviewer can check the card was not changed."
        >
            <div className="flex flex-wrap items-center gap-2">
                <span className="text-muted-foreground">SHA-256 of the canonical JSON</span>
                {form && <InfoTip label="How the digest is computed">{form}</InfoTip>}
                <Hash value={sha256} label="card digest" />
            </div>
        </PanelSection>
    );
}
