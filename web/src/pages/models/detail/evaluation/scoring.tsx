import { IconDeviceFloppy, IconX } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    Checkbox,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    PickDialog,
    useToast,
} from "obp-ui";
import { type FormEvent, useEffect, useState } from "react";
import {
    type GraderConfig,
    type ModelDetail,
    type ModelRow,
    type PromotionInfo,
    type VersionInfo,
    api,
    unwrap,
} from "~/api/client";
import { useAllModels, useJudgeSetting, usePresets } from "~/api/queries";
import { FormRow, FormRows } from "~/components/FormRows";
import { judgeBases, judgeOptions, useJudgePick } from "~/components/JudgeOptions";
import { ErrorLine, errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { metricName } from "~/lib/metrics";
import { JOBS_PATH } from "~/lib/modelLinks";
import { ContractEditor, RubricEditor } from "../../JudgedRows";
import { PromotionEditor, invalidThresholds, metricsFor } from "../../TaskFields";
import { ConfirmAction, type Confirmation } from "../../dialogs";
import { baseNameOf } from "../header";
import { sameList, useReload } from "../settings";
import { TargetEditor } from "./target";

export const JUDGE = "judge";
const INSTALL_JUDGE = "install";

type Open = { open: boolean; onOpenChange: (open: boolean) => void };

function contractKind(detail: ModelDetail): string {
    return detail.contract.labels ? "labels" : detail.contract.kind;
}

function gradersBody(names: string[], detail: ModelDetail): GraderConfig[] {
    const rubric = (detail.judge.rubric ?? detail.judge.default_rubric ?? "").trim();
    return [
        ...(names.includes(JUDGE) ? [{ name: JUDGE, rubric }] : []),
        ...names.filter((name) => name !== JUDGE).map((name) => ({ name })),
    ];
}

function rescored(versions: VersionInfo[]): number {
    return versions.filter((version) => version.status === "ready" && version.score !== null)
        .length;
}

export function mainMetricOf(versions: VersionInfo[], metrics: string[]): string | null {
    const scored = versions.find((version) => version.main_metric);
    return scored?.main_metric ?? metrics[0] ?? null;
}

function versionsText(count: number): string {
    return count === 1 ? "1 version" : `${count} versions`;
}

export function useGraderOptions(detail: ModelDetail) {
    const presets = usePresets();
    const kind = contractKind(detail);
    return (presets.data?.graders ?? [])
        .filter((item) => item.contracts.includes(kind))
        .filter(
            (item) => (item.presets ?? []).length === 0 || item.presets?.includes(detail.preset),
        )
        .map((item) => ({ value: item.name, label: item.label }));
}

export function useJudgeName(detail: ModelDetail): string {
    const models = useAllModels();
    const install = useJudgeSetting();
    if (detail.judge.override) {
        return baseNameOf(models.data, detail.judge.override);
    }
    return install.data?.name
        ? `Install default · ${install.data.name}`
        : `Install default · its base, ${baseNameOf(models.data, detail.base_model)}`;
}

export function judgeShown(detail: ModelDetail, rubric: boolean, names: string[]): boolean {
    return !detail.contract.labels && (detail.judge.used || rubric || names.includes(JUDGE));
}

function GraderChecks({
    options,
    value,
    onChange,
    disabled,
}: {
    options: { value: string; label: string }[];
    value: string[];
    onChange: (next: string[]) => void;
    disabled: boolean;
}) {
    return (
        <span className="flex flex-wrap items-center gap-x-5 gap-y-2">
            {options.map((option) => (
                <Label key={option.value} className="flex items-center gap-2 font-normal">
                    <Checkbox
                        checked={value.includes(option.value)}
                        disabled={disabled}
                        onCheckedChange={(on) =>
                            onChange(
                                on === true
                                    ? [...value, option.value]
                                    : value.filter((item) => item !== option.value),
                            )
                        }
                    />
                    {option.label}
                </Label>
            ))}
        </span>
    );
}

function Footer({
    onCancel,
    disabled,
    loading,
    label,
}: {
    onCancel: () => void;
    disabled: boolean;
    loading: boolean;
    label: string;
}) {
    return (
        <DialogFooter>
            <Button type="button" variant="outline" onClick={onCancel}>
                <IconX aria-hidden="true" />
                Cancel
            </Button>
            <Button type="submit" disabled={disabled} loading={loading}>
                <IconDeviceFloppy aria-hidden="true" />
                {label}
            </Button>
        </DialogFooter>
    );
}

export function GradersDialog({
    row,
    detail,
    versions,
    open,
    onOpenChange,
}: { row: ModelRow; detail: ModelDetail; versions: VersionInfo[] } & Open) {
    const toast = useToast();
    const router = useRouter();
    const can = useCan();
    const reload = useReload(row);
    const presets = usePresets();
    const models = useAllModels();
    const install = useJudgeSetting();
    const current = detail.graders.map((item) => item.name);
    const saved = detail.judge.override ?? INSTALL_JUDGE;
    const [names, setNames] = useState(current);
    const [judge, setJudge] = useState(saved);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const currentKey = current.join(",");
    useEffect(() => {
        if (open) {
            setNames(currentKey ? currentKey.split(",") : []);
            setJudge(saved);
        }
    }, [open, currentKey, saved]);
    const options = useGraderOptions(detail);
    const preset = presets.data?.presets.find((item) => item.key === detail.preset);
    const withJudge = judgeShown(detail, Boolean(preset?.rubric), names);
    const pickJudge = useJudgePick(setJudge);
    const fallback = install.data?.name
        ? `Install default · ${install.data.name}`
        : `Install default · its base, ${baseNameOf(models.data, detail.base_model)}`;
    const gradersChanged = !sameList([...names].sort(), [...current].sort());
    const judgeChanged = judge !== saved;
    const changed = gradersChanged || judgeChanged;
    const count = rescored(versions);
    const save = useMutation({
        mutationFn: async (rescore: boolean) => {
            const path = { params: { path: { name: row.key } } };
            if (gradersChanged) {
                await unwrap(
                    api.PUT("/api/models/{name}/graders", {
                        ...path,
                        body: { graders: gradersBody(names, detail) },
                    }),
                );
            }
            if (judgeChanged) {
                await unwrap(
                    api.PUT("/api/models/{name}/judge", {
                        ...path,
                        body: { model: judge === INSTALL_JUDGE ? null : judge },
                    }),
                );
            }
            return rescore ? unwrap(api.POST("/api/models/{name}/rescore", path)) : null;
        },
        onSuccess: async (started) => {
            await reload();
            onOpenChange(false);
            if (!started || started.versions.length === 0) {
                toast({ title: "Saved", tone: "success" });
                return;
            }
            toast({
                title: `Re-scoring ${versionsText(started.versions.length)}`,
                tone: "success",
                action: {
                    label: "View jobs",
                    onClick: () =>
                        router.history.push(
                            `${JOBS_PATH}?kind=eval&q=${encodeURIComponent(row.key)}`,
                        ),
                },
            });
        },
        onError: (error) =>
            toast({ title: "Not saved", description: errorMessage(error), tone: "destructive" }),
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (count === 0) {
            save.mutate(false);
            return;
        }
        setConfirmation({
            title: `Re-score ${versionsText(count)}?`,
            description: (
                <p>
                    {`Each scored version of ${row.name} runs on its held-out rows again, one job each, so versions stay comparable.`}
                </p>
            ),
            confirmLabel: "Save and re-score",
            run: () => save.mutateAsync(true),
        });
    };
    const close = () => {
        save.reset();
        onOpenChange(false);
    };
    return (
        <>
            <Dialog open={open} onOpenChange={(next) => !next && close()}>
                <DialogContent className="sm:max-w-2xl">
                    <form onSubmit={submit} className="contents" noValidate>
                        <DialogHeader>
                            <DialogTitle>Graders</DialogTitle>
                            <DialogDescription>
                                What scores each answer. Saving re-scores every scored version.
                            </DialogDescription>
                        </DialogHeader>
                        <FormRows labels="narrow">
                            <FormRow
                                label="Graders"
                                tip="The judge, when picked, comes first and gives the main score. Otherwise the first grader does."
                            >
                                <span className="flex flex-col gap-1">
                                    <GraderChecks
                                        options={options}
                                        value={names}
                                        onChange={setNames}
                                        disabled={save.isPending}
                                    />
                                    {names.length === 0 && (
                                        <span className="text-sm text-muted-foreground">
                                            Pick at least one.
                                        </span>
                                    )}
                                </span>
                            </FormRow>
                            {withJudge && (
                                <FormRow
                                    id="scoring-judge"
                                    label="Judge"
                                    tip="Any base on this install. A larger base judges better; it runs as its own job and its scores are cached."
                                >
                                    <PickDialog
                                        id="scoring-judge"
                                        title="Choose the judge"
                                        className="max-w-72"
                                        value={judge}
                                        onChange={pickJudge}
                                        empty="No base matches."
                                        options={judgeOptions(
                                            { value: INSTALL_JUDGE, label: fallback },
                                            judgeBases(models.data, detail.judge.override),
                                            can.admin ? (install.data?.recommended ?? []) : [],
                                        )}
                                    />
                                </FormRow>
                            )}
                        </FormRows>
                        <ErrorLine error={save.error} />
                        <Footer
                            onCancel={close}
                            disabled={!changed || names.length === 0}
                            loading={save.isPending}
                            label={count > 0 ? "Save and re-score" : "Save"}
                        />
                    </form>
                </DialogContent>
            </Dialog>
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(next) => !next && setConfirmation(null)}
            />
        </>
    );
}

export function RuleDialog({
    row,
    detail,
    versions,
    open,
    onOpenChange,
}: { row: ModelRow; detail: ModelDetail; versions: VersionInfo[] } & Open) {
    const toast = useToast();
    const reload = useReload(row);
    const presets = usePresets();
    const [rule, setRule] = useState<PromotionInfo>(detail.promotion);
    const savedRule = JSON.stringify(detail.promotion);
    useEffect(() => {
        if (open) {
            setRule(JSON.parse(savedRule));
        }
    }, [open, savedRule]);
    const metrics = metricsFor(
        presets.data,
        detail.graders.map((item) => item.name),
    );
    const invalid = presets.data ? invalidThresholds(rule, metrics) : [];
    const changed = JSON.stringify(rule) !== savedRule;
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/promotion", {
                    params: { path: { name: row.key } },
                    body: rule,
                }),
            ),
        onSuccess: async () => {
            await reload();
            onOpenChange(false);
            toast({ title: "Deploy rule saved", tone: "success" });
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    const close = () => {
        save.reset();
        onOpenChange(false);
    };
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-3xl">
                <form onSubmit={submit} className="contents" noValidate>
                    <DialogHeader>
                        <DialogTitle>Deploy rule</DialogTitle>
                        <DialogDescription>
                            A version goes live only when every check holds on its held-out rows.
                            Saving re-scores nothing.
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow
                            id="scoring-target"
                            label="Target score"
                            align="start"
                            tip="What good looks like, on the held-out rows and the golden set. When version 0 meets it, no training is needed."
                        >
                            <TargetEditor
                                id="scoring-target"
                                value={rule}
                                metric={metricName(mainMetricOf(versions, metrics))}
                                onChange={setRule}
                            />
                        </FormRow>
                        <FormRow id="scoring-rule" label="Checks" align="start">
                            <PromotionEditor
                                id="scoring-rule"
                                value={rule}
                                metrics={metrics}
                                onChange={setRule}
                            />
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <Footer
                        onCancel={close}
                        disabled={!changed || invalid.length > 0}
                        loading={save.isPending}
                        label="Save"
                    />
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function AnswersDialog({ detail, open, onOpenChange }: { detail: ModelDetail } & Open) {
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-2xl">
                <DialogHeader>
                    <DialogTitle>Answers</DialogTitle>
                    <DialogDescription>What the model answers with.</DialogDescription>
                </DialogHeader>
                {open && (
                    <ContractEditor
                        key={JSON.stringify(detail.contract)}
                        detail={detail}
                        onDone={() => onOpenChange(false)}
                    />
                )}
            </DialogContent>
        </Dialog>
    );
}

export function RubricDialog({ detail, open, onOpenChange }: { detail: ModelDetail } & Open) {
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-2xl">
                <DialogHeader>
                    <DialogTitle>Judge rubric</DialogTitle>
                    <DialogDescription>What the judge checks in each answer.</DialogDescription>
                </DialogHeader>
                {open && (
                    <RubricEditor
                        key={JSON.stringify(detail.graders)}
                        detail={detail}
                        onDone={() => onOpenChange(false)}
                    />
                )}
            </DialogContent>
        </Dialog>
    );
}
