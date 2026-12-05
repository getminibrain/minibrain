import { IconAdjustmentsHorizontal } from "@tabler/icons-react";
import type { ReactNode } from "react";
import type { BaseModelDetail, ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { useFeedbackSummary, useTestExamples } from "~/api/feedbackQueries";
import { useModelTraffic } from "~/api/modelPageQueries";
import { useAllModels, useVersionFiles } from "~/api/queries";
import { PoolLink, PoolPlaces } from "~/components/PoolLink";
import { PanelSection } from "~/components/Section";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { ruleText, targetPercent } from "~/lib/judging";
import { evaluationHref, modelCardHref, modelPageHref, trainHref } from "~/lib/modelLinks";
import { bytes, relativeTime } from "~/lib/time";
import { EditLink } from "./aboutEdit";
import { Clipped, Group, GroupColumns, Mono, Muted, Row } from "./facts";
import { liveOf } from "./makeLive";
import { useTrafficRange } from "./usage";

function DetailsSection({
    title = "Details",
    description,
    children,
}: {
    title?: string;
    description?: string;
    children: ReactNode;
}) {
    return (
        <PanelSection
            icon={IconAdjustmentsHorizontal}
            title={title}
            description={description}
            flush
        >
            <div className="@container flex flex-col divide-y py-1">{children}</div>
        </PanelSection>
    );
}

function gradersText(detail: ModelDetail): string {
    const names = detail.graders.map((grader) => grader.name);
    return names.length > 0 ? [...new Set(names)].join(", ") : "Default for the task";
}

function splitsText(detail: ModelDetail): string | null {
    const counts = detail.dataset_version?.counts;
    if (!counts) {
        return null;
    }
    return `${count(counts.train ?? 0)} train · ${count(counts.eval ?? 0)} held out · ${count(counts.golden ?? 0)} test`;
}

function safetyText(detail: ModelDetail): string | null {
    const safety = detail.safety;
    if (!safety.effective) {
        return null;
    }
    const name = safety.effective_name ?? safety.effective;
    return `${name}${safety.effective_answers ? ", requests and answers" : ", requests"}${safety.source === "install" ? " · from Settings" : ""}`;
}

export function Details({
    row,
    detail,
    versions,
    base,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
    base: BaseModelDetail | undefined;
}) {
    const can = useCan();
    const [range] = useTrafficRange();
    const traffic = useModelTraffic(row.key, range);
    const summary = useFeedbackSummary(row.key);
    const examples = useTestExamples(can.build ? row.key : "");
    const live = liveOf(versions);
    const adapter = useVersionFiles(row.key, live && live.kind !== "prompt" ? live.number : null);
    if (!detail) {
        return null;
    }
    const places = traffic.data?.replicas ?? [];
    const failed = versions.filter((version) => version.status === "failed").length;
    const copied = versions.find((version) => version.duplicated_from)?.duplicated_from;
    const switched =
        new Set(versions.map((version) => version.base_model).filter(Boolean)).size - 1;
    const labels = detail.contract.labels ?? [];
    const instructions = detail.instructions || detail.default_instructions;
    const firstLine = instructions.split("\n").find((line) => line.trim()) ?? "";
    const versionsHref = modelPageHref(row.key, "versions");
    const editLink = (href: string, label: string) =>
        can.build ? <EditLink href={href} label={label} /> : undefined;
    const splits = splitsText(detail);
    const safety = safetyText(detail);
    return (
        <DetailsSection
            title="Current setup"
            description="Used by the next version. Each version page shows what it was trained with."
        >
            <GroupColumns
                left={
                    <>
                        <Group title="Task setup">
                            <Row label="Labels">
                                {labels.length > 0 ? (
                                    <Clipped
                                        text={labels.join(", ")}
                                        className="font-mono text-sm"
                                    />
                                ) : (
                                    <Muted>Free text</Muted>
                                )}
                            </Row>
                            <Row
                                label="Instructions"
                                edit={editLink(
                                    `${trainHref(row.key)}#instructions`,
                                    "Edit instructions",
                                )}
                            >
                                {firstLine ? (
                                    <Clipped
                                        text={`${instructions.replace(/\n+/g, " ")}${detail.instructions ? "" : " (default)"}`}
                                    />
                                ) : (
                                    <Muted>None</Muted>
                                )}
                            </Row>
                            <Row
                                label="Graders"
                                edit={editLink(evaluationHref(row.key), "Edit graders")}
                            >
                                <Clipped text={gradersText(detail)} />
                            </Row>
                            <Row
                                label="Target score"
                                edit={editLink(evaluationHref(row.key), "Edit target score")}
                            >
                                {detail.promotion.target !== null &&
                                detail.promotion.target !== undefined ? (
                                    <Clipped
                                        text={`${targetPercent(detail.promotion.target)} ${(detail.promotion.requires_target ?? true) ? "· required to deploy" : "· a goal only"}`}
                                    />
                                ) : (
                                    <Muted>None</Muted>
                                )}
                            </Row>
                            <Row
                                label="Deploy rule"
                                edit={editLink(evaluationHref(row.key), "Edit deploy rule")}
                            >
                                <Clipped text={ruleText(detail.promotion)} />
                            </Row>
                        </Group>
                        <Group title="Data">
                            <Row label="Splits">
                                {splits ? <Clipped text={splits} /> : <Muted>No data yet</Muted>}
                            </Row>
                            <Row label="Feedback waiting">
                                <Clipped
                                    text={`${count(summary.data?.pending ?? 0)} to review · ${count(summary.data?.accepted ?? 0)} accepted`}
                                    href={`/feedback?model=${encodeURIComponent(row.key)}`}
                                />
                            </Row>
                            {can.build && (
                                <Row label="Test examples">
                                    <Clipped
                                        text={count(examples.data?.length ?? 0)}
                                        href={evaluationHref(row.key, "test-examples")}
                                    />
                                </Row>
                            )}
                        </Group>
                    </>
                }
                right={
                    <>
                        <Group title="Serving">
                            <Row label="Safety">
                                {safety ? <Clipped text={safety} /> : <Muted>None</Muted>}
                            </Row>
                            <Row label="Inputs and answers">
                                <Clipped
                                    text={
                                        detail.request_bodies.kept
                                            ? "Kept in request logs"
                                            : "Not kept"
                                    }
                                    href={`${modelPageHref(row.key, "api")}#request-bodies`}
                                />
                            </Row>
                            <Row label="Pool">
                                {places.length > 0 ? (
                                    <PoolPlaces places={places} />
                                ) : (
                                    <Muted>None</Muted>
                                )}
                            </Row>
                        </Group>
                        <Group title="Lineage">
                            <Row label="Created from">
                                {copied ? (
                                    <Clipped
                                        text={`Copy of ${copied.name} v${copied.number}`}
                                        href={modelPageHref(copied.slug)}
                                    />
                                ) : (
                                    <Clipped text="New" />
                                )}
                            </Row>
                            <Row label="Base switches">
                                <Clipped text={switched > 0 ? count(switched) : "None"} />
                            </Row>
                            <Row label="Versions">
                                <Clipped
                                    text={`${count(versions.length)}${failed > 0 ? ` · ${failed} failed` : ""}`}
                                    href={versionsHref}
                                />
                            </Row>
                        </Group>
                    </>
                }
            />
            <Group title="Integrity" caption="SHA-256, checked each time the weights load.">
                <Row label="Live adapter">
                    {adapter.data?.artifact_id ? (
                        <Mono value={adapter.data.artifact_id} label="Copy live adapter SHA-256" />
                    ) : (
                        <Muted>{live ? "Prompt only, no adapter" : "None"}</Muted>
                    )}
                </Row>
                <Row label="Base weights">
                    {base?.content_hash ? (
                        <Mono value={base.content_hash} label="Copy base SHA-256" />
                    ) : (
                        <Muted>Not recorded</Muted>
                    )}
                </Row>
                <Row label="Model card">
                    {live ? (
                        <Clipped
                            text={`v${live.number} card`}
                            href={modelCardHref(row.key, live.number)}
                        />
                    ) : (
                        <Muted>After a version is live</Muted>
                    )}
                </Row>
            </Group>
        </DetailsSection>
    );
}

function sourceText(base: BaseModelDetail): string {
    if (base.source === "download") {
        return base.repo ? `${base.repo}@${(base.revision ?? "").slice(0, 12)}` : "Catalogue";
    }
    return `Imported from ${base.source_path?.replace(/^\w+:/, "") ?? "a folder"}`;
}

export function BaseDetails({ row, base }: { row: ModelRow; base: BaseModelDetail | undefined }) {
    const models = useAllModels();
    const [range] = useTrafficRange();
    const traffic = useModelTraffic(row.key, range);
    if (!base) {
        return null;
    }
    const places = traffic.data?.replicas ?? [];
    const children = (models.data ?? []).filter(
        (item) => item.kind === "custom" && item.base_model === row.key,
    );
    const serveOnly = base.serve_only ?? row.serve_only;
    return (
        <DetailsSection>
            <GroupColumns
                left=<Group title="Serving">
                    <Row label="Pool">
                        {places.length > 0 ? <PoolPlaces places={places} /> : <Muted>None</Muted>}
                    </Row>
                    <Row label="Training">
                        <Clipped
                            text={serveOnly ? `Serve-only: ${serveOnly.reason}` : "LoRA, QLoRA"}
                        />
                    </Row>
                    <Row label="Updates">
                        {base.update_available ? (
                            <Clipped
                                text={`Newer revision ${(base.latest_revision ?? "").slice(0, 12)} published; this pin stays until you choose`}
                            />
                        ) : (
                            <Muted>Pinned revision is current</Muted>
                        )}
                    </Row>
                </Group>
                right={
                    <>
                        <Group title="Source">
                            <Row label="From">
                                <Clipped text={sourceText(base)} className="font-mono text-sm" />
                            </Row>
                            <Row label="Stored in">
                                {base.store === "s3" ? (
                                    <Clipped text={base.store_label ?? base.storage_path} />
                                ) : (
                                    <span className="flex min-w-0 items-baseline gap-1">
                                        <span className="shrink-0">
                                            {base.store_label ?? "Coordinator disk"} in
                                        </span>
                                        <PoolLink name="local" />
                                    </span>
                                )}
                            </Row>
                        </Group>
                        {children.length > 0 && (
                            <Group title="Lineage">
                                <Row label="Built on it">
                                    <Clipped
                                        text={children.map((child) => child.name).join(", ")}
                                    />
                                </Row>
                            </Group>
                        )}
                    </>
                }
            />
            <Group title="Integrity" caption="SHA-256, checked each time the weights load.">
                <Row label="Weights">
                    {base.content_hash ? (
                        <Mono value={base.content_hash} label="Copy weights SHA-256" />
                    ) : (
                        <Muted>Not recorded</Muted>
                    )}
                </Row>
                <Row label="Files">
                    <Clipped
                        text={`${count(base.files.length)} files · ${bytes(base.size_bytes)} · ${base.verified_at ? `verified ${relativeTime(base.verified_at)}` : "not verified yet"}`}
                        href={modelPageHref(row.key, "files")}
                    />
                </Row>
            </Group>
        </DetailsSection>
    );
}
