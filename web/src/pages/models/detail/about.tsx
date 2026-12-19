import { IconInfoCircle } from "@tabler/icons-react";
import type { ReactNode } from "react";
import type { BaseModelDetail, ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { useModelTraffic } from "~/api/modelPageQueries";
import { useAllModels, useModel, useModelPage, usePresets, useVersions } from "~/api/queries";
import { DemoBadge } from "~/components/DemoBadge";
import { type Place, PoolLink, PoolPlaces } from "~/components/PoolLink";
import { PanelSection } from "~/components/Section";
import { isSystemTag } from "~/components/Tags";
import { count, percent, plural, pointsSize } from "~/lib/format";
import { targetPercent } from "~/lib/judging";
import { metricName } from "~/lib/metrics";
import { evaluationHref, modelCardHref, modelPageHref, modelVersionHref } from "~/lib/modelLinks";
import { bytes, relativeTime } from "~/lib/time";
import { datasetHref } from "~/pages/data/catalogue";
import { useEdit } from "./aboutEdit";
import { AddDataLink } from "./addData";
import { Clipped, Fact, Mono, Muted, Row, parametersText } from "./facts";
import { gpuClassText } from "./gpuClass";
import { baseNameOf, isDeployed } from "./header";
import { liveOf, versionLabel } from "./makeLive";
import { useTrafficRange } from "./usage";

function AboutSection({ children, notes }: { children: ReactNode; notes: ReactNode }) {
    return (
        <PanelSection icon={IconInfoCircle} title="About">
            <div className="@container flex flex-col gap-3">
                <dl className="grid gap-x-4 gap-y-3 @md:grid-cols-2 @xl:grid-cols-3">{children}</dl>
                <dl className="flex flex-col border-t pt-2">{notes}</dl>
            </div>
        </PanelSection>
    );
}

function userTags(row: ModelRow): string[] {
    return row.tags.filter((tag) => !isSystemTag(tag));
}

function replicaCount(running: number, wanted: number | undefined): string {
    const target = wanted ?? running;
    const noun = target === 1 ? "replica" : "replicas";
    return running === target ? `${running} ${noun}` : `${running} of ${target} ${noun}`;
}

function Deployment({
    replicas,
    href,
    pool,
    wanted,
}: {
    replicas: Place[];
    href: string;
    pool: string | null | undefined;
    wanted?: number;
}) {
    const here = pool ? replicas.filter((replica) => replica.pool === pool) : replicas;
    return (
        <span className="flex min-w-0 items-baseline gap-1">
            <Clipped
                text={replicaCount(here.length, pool ? wanted : undefined)}
                href={href}
                className="shrink-0"
            />
            {pool ? (
                <>
                    <span className="shrink-0">on</span>
                    <PoolLink name={pool} />
                </>
            ) : (
                here.length > 0 && (
                    <>
                        <span className="shrink-0">in</span>
                        <PoolPlaces places={replicas} machines={false} />
                    </>
                )
            )}
        </span>
    );
}

function taskText(detail: ModelDetail | undefined, presetLabel: string | undefined): string {
    const contract = detail?.contract;
    const labels = contract?.labels ?? [];
    const fields = Object.keys(
        (contract?.json_schema?.properties as Record<string, unknown> | undefined) ?? {},
    );
    if (contract?.kind === "json" && fields.length > 0) {
        return `JSON · ${plural(fields.length, "field")}`;
    }
    if (labels.length > 0) {
        return `${presetLabel ?? "Labels"} · ${plural(labels.length, "label")}`;
    }
    return presetLabel ?? "Chat";
}

function scoreText(version: VersionInfo): string {
    return version.score === null
        ? versionLabel(version)
        : `${versionLabel(version)} · ${percent(version.score)} ${metricName(version.main_metric).toLowerCase()}`;
}

const TOLERANCE = 1e-9;

function scoredNewestFirst(versions: VersionInfo[]): VersionInfo[] {
    return versions
        .filter((version) => version.status === "ready" && version.score !== null)
        .sort((a, b) => b.number - a.number);
}

function targetState(target: number, versions: VersionInfo[], live: VersionInfo | undefined) {
    const scored = scoredNewestFirst(versions);
    const meets = (version: VersionInfo) => (version.score ?? 0) >= target - TOLERANCE;
    const shown = live && live.score !== null ? live : (scored.find(meets) ?? scored[0]);
    if (!shown || shown.score === null) {
        return "not scored yet";
    }
    const who = shown === live ? `live v${shown.number}` : `v${shown.number}`;
    return meets(shown)
        ? `${who} meets it`
        : `${who} ${pointsSize(target - shown.score)} pts short`;
}

function targetText(
    detail: ModelDetail | undefined,
    versions: VersionInfo[],
    live: VersionInfo | undefined,
): string | null {
    const target = detail?.promotion.target;
    if (target === null || target === undefined) {
        return null;
    }
    return `${targetPercent(target)} · ${targetState(target, versions, live)}`;
}

function createdText(page: ReturnType<typeof useModelPage>["data"]): string {
    const when = page?.created_at ? relativeTime(page.created_at) : null;
    return [page?.created_by, when].filter(Boolean).join(" · ") || "Unknown";
}

export function About({
    row,
    detail,
    versions,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
}) {
    const edit = useEdit(row);
    const models = useAllModels();
    const presets = usePresets();
    const page = useModelPage(row.key);
    const model = useModel(row.key);
    const pending = !detail && model.isLoading;
    const versionsPending = useVersions(row.key).isLoading;
    const [range] = useTrafficRange();
    const traffic = useModelTraffic(row.key, range);
    const preset = presets.data?.presets.find((item) => item.key === detail?.preset);
    const live = isDeployed(row) ? liveOf(versions) : undefined;
    const current = liveOf(versions);
    const data = detail?.dataset_version;
    const tags = userTags(row);
    const target = targetText(detail, versions, live);
    return (
        <AboutSection
            notes={
                <>
                    <Row label="Live version note" loading={versionsPending}>
                        {live?.note ? (
                            <Clipped
                                text={live.note}
                                href={modelVersionHref(row.key, live.number)}
                            />
                        ) : (
                            <Muted>{live ? "No note" : "Not deployed"}</Muted>
                        )}
                    </Row>
                    <Row label="Description" edit={edit("description")}>
                        {row.description ? <Clipped text={row.description} /> : <Muted>None</Muted>}
                    </Row>
                </>
            }
        >
            <Fact label="Task" loading={pending}>
                <Clipped text={taskText(detail, preset?.label)} href={evaluationHref(row.key)} />
            </Fact>
            <Fact label="Live" loading={versionsPending}>
                {live ? (
                    <Clipped text={scoreText(live)} href={modelVersionHref(row.key, live.number)} />
                ) : (
                    <Muted>Not deployed</Muted>
                )}
            </Fact>
            <Fact label="Model card" loading={versionsPending}>
                {current ? (
                    <Clipped
                        text={`v${current.number} card`}
                        href={modelCardHref(row.key, current.number)}
                    />
                ) : (
                    <Muted>No version yet</Muted>
                )}
            </Fact>
            <Fact label="Target" loading={pending || versionsPending}>
                {target ? (
                    <Clipped text={target} href={evaluationHref(row.key, "scores")} />
                ) : (
                    <Muted>Not set</Muted>
                )}
            </Fact>
            <Fact label="Base">
                <Clipped
                    text={baseNameOf(models.data, row.base_model)}
                    href={modelPageHref(row.base_model ?? "")}
                />
            </Fact>
            <Fact label="Data" loading={pending}>
                {data && detail?.dataset ? (
                    <span className="flex min-w-0 items-center gap-2">
                        <Clipped
                            text={`${detail.dataset_name ?? detail.dataset} v${data.number ?? "–"} · ${count(data.rows)} rows`}
                            href={datasetHref(detail.dataset)}
                        />
                        <DemoBadge demo={detail.dataset_demo} />
                    </span>
                ) : (
                    <AddDataLink slug={row.key} />
                )}
            </Fact>
            <Fact label="Deployed">
                {isDeployed(row) ? (
                    <Deployment
                        replicas={traffic.data?.replicas ?? []}
                        href={modelPageHref(row.key, "monitoring")}
                        pool={row.deployment.pool}
                        wanted={row.deployment.replicas}
                    />
                ) : (
                    <Muted>Not deployed</Muted>
                )}
            </Fact>
            {isDeployed(row) && (
                <Fact label="GPU class">
                    <Clipped text={gpuClassText(row)} />
                </Fact>
            )}
            <Fact label="API name">
                <Mono value={row.key} label="Copy API name" />
            </Fact>
            <Fact label="Tags" edit={edit("tags")}>
                {tags.length > 0 ? <Clipped text={tags.join(", ")} /> : <Muted>None</Muted>}
            </Fact>
            <Fact label="Created" loading={page.isLoading}>
                <Clipped text={createdText(page.data)} />
            </Fact>
            <Fact label="Updated">
                <Clipped text={relativeTime(row.updated_at)} />
            </Fact>
        </AboutSection>
    );
}

export function BaseAbout({ row, base }: { row: ModelRow; base: BaseModelDetail | undefined }) {
    const edit = useEdit(row);
    const [range] = useTrafficRange();
    const traffic = useModelTraffic(row.key, range);
    const page = useModelPage(row.key);
    const size = [
        base?.parameters ? `${parametersText(base.parameters)} parameters` : null,
        base?.context_tokens ? `${count(base.context_tokens)}-token context` : null,
    ]
        .filter(Boolean)
        .join(" · ");
    return (
        <AboutSection
            notes={
                <Row label="Description" edit={edit("description")}>
                    {row.description ? <Clipped text={row.description} /> : <Muted>None</Muted>}
                </Row>
            }
        >
            <Fact label="Publisher">
                <Clipped text={base?.publisher ?? row.publisher ?? "–"} />
            </Fact>
            <Fact label="Size">
                <Clipped text={size || "–"} />
            </Fact>
            <Fact label="Licence">
                {base?.license_url ? (
                    <Clipped text={base.license_name ?? "Licence"} href={base.license_url} />
                ) : (
                    <Clipped text={base?.license_name ?? base?.license ?? "–"} />
                )}
            </Fact>
            <Fact label="Deployed">
                {isDeployed(row) ? (
                    <Deployment
                        replicas={traffic.data?.replicas ?? []}
                        href={modelPageHref(row.key, "monitoring")}
                        pool={row.deployment.pool}
                        wanted={row.deployment.replicas}
                    />
                ) : (
                    <Muted>Not deployed</Muted>
                )}
            </Fact>
            {isDeployed(row) && (
                <Fact label="GPU class">
                    <Clipped text={gpuClassText(row)} />
                </Fact>
            )}
            <Fact label="Memory to serve">
                <Clipped text={base?.needed_bytes ? bytes(base.needed_bytes) : "–"} />
            </Fact>
            <Fact label="API name">
                <Mono value={row.key} label="Copy API name" />
            </Fact>
            <Fact label="Tags" edit={edit("tags")}>
                {userTags(row).length > 0 ? (
                    <Clipped text={userTags(row).join(", ")} />
                ) : (
                    <Muted>None</Muted>
                )}
            </Fact>
            <Fact label="Added">
                <Clipped text={createdText(page.data)} />
            </Fact>
            <Fact label="Last used">
                <Clipped text={base?.last_used_at ? relativeTime(base.last_used_at) : "Never"} />
            </Fact>
        </AboutSection>
    );
}
