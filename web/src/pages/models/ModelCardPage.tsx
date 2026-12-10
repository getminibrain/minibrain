import {
    IconBraces,
    IconChevronDown,
    IconDownload,
    IconMarkdown,
    IconPackages,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import {
    Breadcrumbs,
    Button,
    Card,
    CardContent,
    type Crumb,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    PageContents,
    Textarea,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { api, unwrap } from "~/api/client";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { PageHeader, PageHeaderSkeleton } from "~/components/PageHeader";
import { PublisherLogo } from "~/components/PublisherLogo";
import {
    ErrorLine,
    Page,
    PanelColumns,
    PanelSections,
    SkeletonPanel,
    Stat,
    errorMessage,
} from "~/components/Section";
import { SkeletonFacts, SkeletonText } from "~/components/Skeletons";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { percent, pointsSize } from "~/lib/format";
import {
    modelAibomHref,
    modelCardDownloadHref,
    modelPageHref,
    versionCrumb,
    versionNumberOf,
} from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import {
    ApprovalsSection,
    BaseSection,
    CARD_CONTENTS,
    CardState,
    IntegritySection,
    LimitsSection,
    PurposeSection,
    UseSection,
} from "./ModelCardSections";
import { DataSection } from "./card/data";
import { EvaluationSection, KIND_NAMES } from "./card/evaluation";
import { type ModelCard, scoreWord } from "./card/parts";
import { TrainingSection } from "./card/training";

const BUSY = new Set(["training", "evaluating"]);

type Target = { slug: string; number: number };

function cardKey(target: Target) {
    return ["model", target.slug, "card", target.number] as const;
}

function cardPath(target: Target) {
    return { params: { path: { name: target.slug, number: target.number } } };
}

function useModelCard(target: Target) {
    return useQuery({
        queryKey: cardKey(target),
        queryFn: () =>
            unwrap(api.GET("/api/models/{name}/versions/{number}/card", cardPath(target))),
        refetchInterval: (query) =>
            BUSY.has(query.state.data?.card.version.status ?? "") ? 2000 : false,
    });
}

function Change({ value }: { value: number | null | undefined }) {
    if (value === null || value === undefined) {
        return <span className="text-muted-foreground">–</span>;
    }
    const points = pointsSize(value);
    if (points === "0.0") {
        return <span className="text-muted-foreground">Same</span>;
    }
    return value > 0 ? (
        <span className="text-success">{`+${points} pts`}</span>
    ) : (
        <span className="text-destructive">{`−${points} pts`}</span>
    );
}

function Summary({ card }: { card: ModelCard }) {
    const version = card.version;
    const baseline = card.evaluation.prompt_only;
    return (
        <Card>
            <CardContent className="flex flex-wrap gap-x-8 gap-y-4">
                <Stat label="Kind" value={KIND_NAMES[version.kind] ?? version.kind} />
                <Stat label="Status" value={<CardState state={version.state} />} />
                <Stat
                    label={`Held-out ${scoreWord(card)}`}
                    value={percent(card.evaluation.held_out?.accuracy)}
                />
                <Stat
                    label={baseline ? `vs baseline v${baseline.number}` : "vs baseline"}
                    value={<Change value={baseline?.accuracy_change} />}
                />
                <Stat
                    label="Created"
                    value={<When value={version.created_at} className="text-muted-foreground" />}
                />
                <Stat label="Owner" value={card.use.owner} />
                {version.note && (
                    <p className="basis-full truncate" title={version.note}>
                        <span className="text-muted-foreground">Why this version exists: </span>
                        {version.note}
                    </p>
                )}
            </CardContent>
        </Card>
    );
}

type Draft = { intended_use: string; known_limits: string };

type Focus = keyof Draft;

function EditDialog({
    target,
    card,
    focus,
    onOpenChange,
}: {
    target: Target;
    card: ModelCard;
    focus: Focus;
    onOpenChange: (open: boolean) => void;
}) {
    const client = useQueryClient();
    const [draft, setDraft] = useState<Draft>({
        intended_use: card.use.intended_use,
        known_limits: card.limits.known_limits,
    });
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/versions/{number}/card", {
                    ...cardPath(target),
                    body: draft,
                }),
            ),
        onSuccess: (data) => {
            client.setQueryData(cardKey(target), data);
            onOpenChange(false);
        },
    });
    return (
        <Dialog open onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <form
                    noValidate
                    className="contents"
                    onSubmit={(event) => {
                        event.preventDefault();
                        save.mutate();
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>{`Edit the card for v${card.version.number}`}</DialogTitle>
                        <DialogDescription>
                            Stored with this version only. Each change is written to the audit log
                            and changes the card's digest.
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow id="card-use" label="Intended use" align="start">
                            <FormControl
                                width="full"
                                hint="Who should use it, for what, and what it must not be used for."
                            >
                                <Textarea
                                    id="card-use"
                                    autoFocus={focus === "intended_use"}
                                    rows={3}
                                    maxLength={2000}
                                    value={draft.intended_use}
                                    onChange={(event) =>
                                        setDraft({ ...draft, intended_use: event.target.value })
                                    }
                                />
                            </FormControl>
                        </FormRow>
                        <FormRow id="card-limits" label="Known limits" align="start">
                            <FormControl
                                width="full"
                                hint="What reviewers found that the scores do not show."
                            >
                                <Textarea
                                    id="card-limits"
                                    autoFocus={focus === "known_limits"}
                                    rows={5}
                                    maxLength={10000}
                                    value={draft.known_limits}
                                    onChange={(event) =>
                                        setDraft({ ...draft, known_limits: event.target.value })
                                    }
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button type="submit" loading={save.isPending}>
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

function Downloads({ target }: { target: Target }) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline">
                    <IconDownload aria-hidden />
                    Download
                    <IconChevronDown aria-hidden />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
                <DropdownMenuItem asChild>
                    <a href={modelCardDownloadHref(target.slug, target.number, "md")} download>
                        <IconMarkdown aria-hidden />
                        Markdown
                    </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                    <a href={modelCardDownloadHref(target.slug, target.number, "json")} download>
                        <IconBraces aria-hidden />
                        JSON
                    </a>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                    <a href={modelAibomHref(target.slug, target.number)} download>
                        <IconPackages aria-hidden />
                        AI-BOM (CycloneDX)
                    </a>
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

const READING = "flex w-full max-w-4xl min-w-0 flex-col gap-4";

function Reading({ children }: { children: ReactNode }) {
    return (
        <div className="@container/card">
            <div className="flex justify-center gap-8">
                <div className={READING}>{children}</div>
                <aside className="hidden w-48 shrink-0 @min-[70rem]/card:block">
                    <PageContents
                        items={CARD_CONTENTS}
                        title="On this card"
                        label="Model card sections"
                        className="sticky top-8"
                    />
                </aside>
            </div>
        </div>
    );
}

function CardView({
    target,
    card,
    sha256,
    form,
}: {
    target: Target;
    card: ModelCard;
    sha256: string;
    form: string | undefined;
}) {
    const [editing, setEditing] = useState<Focus | null>(null);
    const can = useCan();
    return (
        <Reading>
            <PageHeader
                title={`${card.version.name} v${card.version.number}`}
                crumbs={[
                    { label: "Models", href: modelsHref() },
                    { label: card.version.name, href: modelPageHref(target.slug) },
                    {
                        label: `v${card.version.number}`,
                        href: modelPageHref(target.slug, "versions"),
                    },
                    { label: "Model card" },
                ]}
                icon={<PublisherLogo name={card.version.name} size="lg" />}
                caption="Model card and validation report, built from the stored version, its data, its scores and the audit log."
                actions={<Downloads target={target} />}
            />
            <Summary card={card} />
            <PanelSections>
                <PurposeSection card={card} />
                <UseSection
                    card={card}
                    onEdit={can.build ? () => setEditing("intended_use") : undefined}
                />
                <BaseSection card={card} />
                <DataSection card={card} />
                <TrainingSection card={card} />
                <EvaluationSection card={card} />
                <LimitsSection
                    card={card}
                    onEdit={can.build ? () => setEditing("known_limits") : undefined}
                />
                <ApprovalsSection card={card} />
                <IntegritySection sha256={sha256} form={form} />
            </PanelSections>
            {editing && (
                <EditDialog
                    target={target}
                    card={card}
                    focus={editing}
                    onOpenChange={(open) => !open && setEditing(null)}
                />
            )}
        </Reading>
    );
}

function cardCrumbs(slug: string, number: number | null): Crumb[] {
    return [
        { label: "Models", href: modelsHref() },
        { label: slug, href: modelPageHref(slug) },
        {
            label: versionCrumb(number),
            href: number === null ? undefined : modelPageHref(slug, "versions"),
        },
        { label: "Model card" },
    ];
}

function CardMissing({
    slug,
    number,
    detail,
}: { slug: string; number: number | null; detail?: string }) {
    return (
        <NotFoundState
            title="Model card not found"
            primary={{ label: "Go to Versions", href: modelPageHref(slug, "versions") }}
            secondary={{ label: "Go to Models", href: modelsHref() }}
            detail={detail}
        >
            {number === null
                ? `${slug} has no version with that number.`
                : `There is no card for ${slug} v${number}. The model or the version may have been deleted.`}
        </NotFoundState>
    );
}

function CardPage({ target }: { target: Target }) {
    const card = useModelCard(target);
    if (card.data) {
        return (
            <CardView
                target={target}
                card={card.data.card}
                sha256={card.data.sha256}
                form={card.data.canonical_form}
            />
        );
    }
    if (card.isLoading) {
        return (
            <>
                <PageHeaderSkeleton
                    label="Loading the model card"
                    crumbs={cardCrumbs(target.slug, target.number)}
                />
                <PanelSections>
                    <PanelColumns>
                        <SkeletonPanel>
                            <SkeletonFacts rows={5} />
                        </SkeletonPanel>
                        <SkeletonPanel>
                            <SkeletonFacts rows={5} />
                        </SkeletonPanel>
                    </PanelColumns>
                    <SkeletonPanel>
                        <SkeletonText lines={4} />
                    </SkeletonPanel>
                </PanelSections>
            </>
        );
    }
    return (
        <>
            <Breadcrumbs items={cardCrumbs(target.slug, target.number)} />
            {card.error ? (
                <QueryError
                    error={card.error}
                    retry={card.refetch}
                    notFound={
                        <CardMissing
                            slug={target.slug}
                            number={target.number}
                            detail={errorMessage(card.error)}
                        />
                    }
                />
            ) : null}
        </>
    );
}

export function ModelCardPage() {
    const params = useParams({ strict: false }) as { name?: string; number?: string };
    const slug = params.name ?? "";
    const number = versionNumberOf(params.number);
    return (
        <Page wide>
            {number === null ? (
                <>
                    <Breadcrumbs items={cardCrumbs(slug, null)} />
                    <CardMissing slug={slug} number={null} />
                </>
            ) : (
                <CardPage key={`${slug}:${number}`} target={{ slug, number }} />
            )}
        </Page>
    );
}
