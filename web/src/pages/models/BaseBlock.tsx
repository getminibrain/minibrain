import { IconArrowsExchange, IconBox, IconListSearch, IconPackages } from "@tabler/icons-react";
import { Button, Link, PickSelect } from "obp-ui";
import type { ReactNode } from "react";
import type { CatalogResponse, CatalogVariantInfo } from "~/api/client";
import { NewTabIcon, useNewTab } from "~/components/NewTab";
import { PublisherLogo } from "~/components/PublisherLogo";
import { SkeletonText } from "~/components/Skeletons";
import type { Tone } from "~/components/models/StatusText";
import { modelPageHref } from "~/lib/modelLinks";
import { bytes } from "~/lib/time";
import { Licence, needsLicence } from "./AddModelSummary";
import { Checklist, type SourcePlan } from "./BaseSource";
import {
    ActionLine,
    ComputeAdvice,
    DiskLine,
    type DiskNeed,
    Dot,
    InlineAction,
    ServeOnlyLine,
} from "./BaseSummary";
import { type BaseOption, logoPublisher } from "./baseOptions";
import { formatUse, scheme, trainable } from "./formats";

const PICK_ID = "base-model";

type BaseState = { tone: Tone; text: string; active?: boolean };

const ADDED_STATES: Record<string, BaseState> = {
    available: { tone: "success", text: "On this install" },
    downloading: { tone: "info", text: "Downloading to this install", active: true },
    importing: { tone: "info", text: "Importing to this install", active: true },
    missing: { tone: "warning", text: "On this install, but its files are missing" },
};

function baseState(
    option: BaseOption | null,
    need: DiskNeed,
    importing: boolean,
    blocked = false,
): BaseState | null {
    if (need && blocked) {
        return { tone: "neutral", text: `Not on this install · ${bytes(need.size)}` };
    }
    if (need) {
        const what = need.verb === "import" ? "Copied into this install" : "Downloads";
        return { tone: "info", text: `${what} when you create · ${bytes(need.size)}` };
    }
    if (importing) {
        return { tone: "info", text: "Copied into this install when you create" };
    }
    return ADDED_STATES[option?.added?.availability.state ?? ""] ?? null;
}

function factsOf(option: BaseOption): string {
    return [
        option.publisher,
        option.params ? `${option.params} parameters` : null,
        option.entry?.license_name ?? null,
    ]
        .filter(Boolean)
        .join(" · ");
}

function formatLabel(variant: CatalogVariantInfo): string {
    const name = variant.format === "gguf" ? `GGUF ${scheme(variant)}` : scheme(variant);
    return `${name} · ${formatUse(variant)}`;
}

function FormatPick({
    plan,
    onVariant,
}: {
    plan: SourcePlan;
    onVariant: (variant: string) => void;
}) {
    if (plan.target.kind !== "catalogue" || !plan.variant) {
        return null;
    }
    return (
        <div className="w-fit max-w-full shrink-0">
            <PickSelect
                id="create-format"
                ariaLabel="Format"
                compact
                value={plan.variant.id}
                onChange={onVariant}
                options={plan.target.entry.variants.map((variant) => ({
                    value: variant.id,
                    label: formatLabel(variant),
                    meta: bytes(variant.size_bytes),
                }))}
            />
        </div>
    );
}

function Tile({ children }: { children: ReactNode }) {
    return (
        <span
            aria-hidden="true"
            className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground [&_svg]:size-5"
        >
            {children}
        </span>
    );
}

function Header({
    logo,
    title,
    facts,
    action,
}: {
    logo: ReactNode;
    title: ReactNode;
    facts?: ReactNode;
    action: ReactNode;
}) {
    return (
        <div className="flex items-center gap-3 px-3 py-2.5">
            {logo}
            <div className="flex min-w-0 flex-1 flex-col">
                <span className="truncate font-medium">{title}</span>
                {facts && (
                    <span className="text-sm text-pretty text-muted-foreground tabular-nums">
                        {facts}
                    </span>
                )}
            </div>
            {action}
        </div>
    );
}

function ChangeButton({ onPick }: { onPick: () => void }) {
    return (
        <Button
            id={PICK_ID}
            type="button"
            variant="outline"
            aria-label="Change base model"
            aria-haspopup="dialog"
            onClick={onPick}
        >
            <IconArrowsExchange aria-hidden="true" />
            Change
        </Button>
    );
}

function Frame({ children }: { children: ReactNode }) {
    return (
        <div className="@container flex w-full min-w-0 flex-col rounded-lg border">{children}</div>
    );
}

function Empty({ invalid, onPick }: { invalid: boolean; onPick: () => void }) {
    return (
        <Frame>
            <Header
                logo={
                    <Tile>
                        <IconBox />
                    </Tile>
                }
                title="No base model yet"
                facts="Every model starts from one."
                action={
                    <Button
                        id={PICK_ID}
                        type="button"
                        aria-haspopup="dialog"
                        aria-invalid={invalid || undefined}
                        onClick={onPick}
                    >
                        <IconListSearch aria-hidden="true" />
                        Pick a base model
                    </Button>
                }
            />
        </Frame>
    );
}

function MissingFiles({ option, onPick }: { option: BaseOption; onPick: () => void }) {
    const newTab = useNewTab(true);
    return (
        <>
            {option.baseKey && (
                <>
                    <Link
                        href={modelPageHref(option.baseKey)}
                        className="font-medium text-primary hover:underline"
                        {...newTab}
                    >
                        Download again
                        <NewTabIcon force />
                    </Link>
                    <Dot />
                </>
            )}
            <InlineAction onClick={onPick}>Pick another</InlineAction>
        </>
    );
}

function StateRow({
    state,
    format,
    actions,
}: {
    state: BaseState | null;
    format: ReactNode;
    actions?: ReactNode;
}) {
    if (!state && !format) {
        return null;
    }
    return (
        <div className="flex min-h-12 flex-wrap items-center gap-x-4 gap-y-2 border-t px-3 py-2">
            {format}
            {state && (
                <ActionLine tone={state.tone} active={state.active} text={state.text}>
                    {actions}
                </ActionLine>
            )}
        </div>
    );
}

function Footer({ children }: { children: ReactNode }) {
    return <div className="flex flex-col gap-2.5 border-t px-3 py-3 empty:hidden">{children}</div>;
}

function ImportBlock({
    text,
    plan,
    need,
    onPick,
}: {
    text: string;
    plan: SourcePlan;
    need: DiskNeed;
    onPick: () => void;
}) {
    const found = plan.target.kind === "path" && !plan.checking ? plan.found : undefined;
    const where = found ? (found.source_type === "s3" ? "S3" : "Folder") : null;
    const facts = found
        ? [where, found.architecture, found.files ? `${found.files} files` : null]
              .filter(Boolean)
              .join(" · ")
        : null;
    const failed = found?.checks?.filter((check) => !check.ok) ?? [];
    return (
        <Frame>
            <Header
                logo={
                    <Tile>
                        <IconPackages />
                    </Tile>
                }
                title={found?.name || <span className="font-mono">{text}</span>}
                facts={
                    found?.name ? (
                        <>
                            <span className="font-mono">{text}</span>
                            {facts && ` · ${facts}`}
                        </>
                    ) : (
                        facts
                    )
                }
                action={<ChangeButton onPick={onPick} />}
            />
            {plan.checking ? (
                <div className="border-t px-3 py-3">
                    <SkeletonText label="Checking the path" lines={1} className="w-48" />
                </div>
            ) : (
                <StateRow state={found?.ok ? baseState(null, need, true) : null} format={null} />
            )}
            {failed.length > 0 && (
                <div className="border-t">
                    <Checklist checks={failed} />
                </div>
            )}
            <Footer>
                {found && !found.checks?.length && (
                    <ActionLine
                        tone="destructive"
                        text={found.problem ?? "Cannot read this path"}
                    />
                )}
                {found?.ok && (
                    <p className="text-muted-foreground">
                        {found.match
                            ? `Matches ${found.match}; files are checked against its catalogue checksums.`
                            : "No catalogue match: it imports as not verified."}
                    </p>
                )}
                <DiskLine need={need} />
            </Footer>
        </Frame>
    );
}

export function BaseBlock({
    option,
    importText,
    plan,
    need,
    catalog,
    loading,
    accepted,
    onAccepted,
    licenceError,
    invalid,
    onPick,
    onVariant,
}: {
    option: BaseOption | null;
    importText: string | null;
    plan: SourcePlan;
    need: DiskNeed;
    catalog: CatalogResponse | undefined;
    loading: boolean;
    accepted: boolean;
    onAccepted: (accepted: boolean) => void;
    licenceError?: string;
    invalid: boolean;
    onPick: () => void;
    onVariant: (variant: string) => void;
}) {
    if (loading) {
        return (
            <Frame>
                <div className="px-3 py-3">
                    <SkeletonText label="Loading the catalogue" lines={2} />
                </div>
            </Frame>
        );
    }
    if (!option && importText) {
        return <ImportBlock text={importText} plan={plan} need={need} onPick={onPick} />;
    }
    if (!option) {
        return <Empty invalid={invalid} onPick={onPick} />;
    }
    const variant = plan.variant ?? option.variant;
    const entry = plan.target.kind === "catalogue" ? plan.target.entry : option.entry;
    const state = baseState(option, need, false, Boolean(plan.blocked));
    const missing = option.added?.availability.state === "missing" && !need;
    const tooLarge = variant?.fit.level === "insufficient" && catalog;
    return (
        <Frame>
            <Header
                logo={
                    <PublisherLogo
                        publisher={logoPublisher(option)}
                        name={option.name}
                        modelKey={option.baseKey ?? undefined}
                    />
                }
                title={option.name}
                facts={factsOf(option)}
                action={<ChangeButton onPick={onPick} />}
            />
            <StateRow
                state={state}
                format={<FormatPick plan={plan} onVariant={onVariant} />}
                actions={missing ? <MissingFiles option={option} onPick={onPick} /> : undefined}
            />
            <Footer>
                {tooLarge && (
                    <ComputeAdvice
                        option={{ ...option, variant }}
                        catalog={catalog}
                        onPickAnother={onPick}
                    />
                )}
                <DiskLine need={need} />
                {variant && !trainable(variant) && (
                    <ServeOnlyLine entry={entry} onVariant={onVariant} onPickAnother={onPick} />
                )}
                {needsLicence(plan) && plan.blocked && (
                    <ActionLine tone="warning" text={plan.blocked} />
                )}
                {needsLicence(plan) && !plan.blocked && (
                    <Licence
                        id="create-licence"
                        option={option}
                        plan={plan}
                        accepted={accepted}
                        onAccepted={onAccepted}
                        error={licenceError}
                    />
                )}
            </Footer>
        </Frame>
    );
}
