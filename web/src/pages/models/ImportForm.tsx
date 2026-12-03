import { IconArrowLeft, IconDownload } from "@tabler/icons-react";
import { Button, Input } from "obp-ui";
import { useEffect, useRef, useState } from "react";
import type { CatalogResponse } from "~/api/client";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import {
    ConnectionChoice,
    type ImportPick,
    classify,
    looksLikeSource,
    useSourcePlan,
} from "./BaseSource";
import { catalogueOption } from "./baseOptions";
import { ProblemBox, Result, diskShort, sizeText } from "./importPreview";
import { STARTS, SourceChoice, type SourceKind, detectKind, kindInfo } from "./importSources";

function Prompt({ kind }: { kind: SourceKind }) {
    return (
        <div className="flex flex-col gap-1 rounded-lg border border-dashed px-3 py-3 text-muted-foreground">
            <span className="text-foreground">
                {kind === "hub" ? "Paste a model id or link" : "Paste where the model is"}
            </span>
            <span className="text-sm">
                minibrain reads its files and checks them before anything is copied: name, size,
                format, licence and which pool it fits show here.
            </span>
        </div>
    );
}

function planText(kind: SourceKind, text: string): string {
    const value = text.trim();
    if (value === STARTS[kind]) {
        return "";
    }
    if (kind === "folder" && value && !value.startsWith("/") && !value.startsWith("~")) {
        return "";
    }
    return value;
}

function seededKind(seed: string, hubOff: string | null): SourceKind {
    const found = looksLikeSource(seed) ? detectKind(seed) : null;
    if (found) {
        return found;
    }
    return hubOff ? "s3" : "hub";
}

export function ImportForm({
    seed,
    catalog,
    onUse,
    onBack,
    intro,
}: {
    seed: string;
    catalog: CatalogResponse | undefined;
    onUse: (pick: ImportPick) => void;
    onBack?: () => void;
    intro?: string;
}) {
    const hubOff =
        catalog?.downloads_allowed === false
            ? "the Model sources policy allows imported files only."
            : null;
    const [kind, setKind] = useState<SourceKind>(() => seededKind(seed, hubOff));
    const [texts, setTexts] = useState<Record<SourceKind, string>>(() => {
        const start = { ...STARTS };
        if (looksLikeSource(seed)) {
            start[seededKind(seed, hubOff)] = seed.trim();
        }
        return start;
    });
    const [connection, setConnection] = useState<number | null>(null);
    const [accepted, setAccepted] = useState(false);
    const field = useRef<HTMLInputElement>(null);
    const lastSeed = useRef(seed);
    useEffect(() => {
        if (seed === lastSeed.current) {
            return;
        }
        lastSeed.current = seed;
        const found = looksLikeSource(seed) ? detectKind(seed) : null;
        if (found) {
            setKind(found);
            setTexts((current) => ({ ...current, [found]: seed.trim() }));
        }
    }, [seed]);
    const text = texts[kind];
    const entries = catalog?.entries ?? [];
    const resolved = planText(kind, text);
    const target = classify(resolved, entries);
    const variant = target.kind === "catalogue" ? catalogueOption(target.entry).variant : null;
    const plan = useSourcePlan({
        text: resolved,
        variant: variant?.id ?? "",
        accepted,
        connection: kind === "s3" ? connection : null,
    });
    const free = catalog?.store_free_bytes;
    const info = kindInfo(kind);
    const relative = kind === "folder" && text.trim() !== "" && resolved === "";
    const size =
        plan.target.kind === "catalogue" && !plan.installedKey
            ? (plan.variant?.size_bytes ?? 0)
            : plan.target.kind === "path"
              ? (plan.found?.size_bytes ?? 0)
              : 0;
    const noRoom = diskShort(size, free);
    const licencePending =
        plan.target.kind === "catalogue" && !plan.installedKey && !plan.blocked && !accepted;
    const pick: ImportPick | null =
        plan.target.kind === "catalogue" && !plan.blocked && !licencePending
            ? {
                  kind: "catalogue",
                  entry: plan.target.entry,
                  variant: plan.variant?.id ?? "",
                  accepted: accepted || Boolean(plan.installedKey),
              }
            : plan.target.kind === "path" && plan.found?.ok
              ? {
                    kind: "import",
                    text: resolved,
                    connection: plan.found.connection_id ?? connection,
                }
              : null;
    const usable = pick && !noRoom ? pick : null;
    const use = () => usable && onUse(usable);
    const change = (value: string) => {
        const found = detectKind(value);
        const moved = found && found !== "hub" && found !== kind ? found : null;
        const next = moved ?? kind;
        setTexts((current) => ({ ...current, [next]: value }));
        if (moved) {
            setKind(moved);
        }
        setAccepted(false);
    };
    const failed = plan.target.kind === "path" && plan.found && !plan.found.ok && !plan.checking;
    const footnote = noRoom
        ? "Not enough disk space for this model."
        : failed || relative
          ? "Fix the problem above to import it."
          : licencePending
            ? "Accept the licence to continue."
            : plan.target.kind === "catalogue" || (plan.target.kind === "empty" && kind === "hub")
              ? "Downloads when you add the model; every file gets a SHA-256."
              : "Copied in when you add the model and checked file by file.";
    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="-mx-1 flex min-h-0 flex-1 flex-col gap-field overflow-y-auto px-1 pt-1 pb-4">
                {intro && <p className="text-muted-foreground">{intro}</p>}
                <FormRows labels="narrow">
                    <SourceChoice
                        kind={kind}
                        hubOff={hubOff}
                        onKind={(next) => {
                            setKind(next);
                            setAccepted(false);
                            window.requestAnimationFrame(() => field.current?.focus());
                        }}
                    />
                    <FormRow id="import-location" label={info.label} align="start">
                        <FormControl width="full">
                            <Input
                                ref={field}
                                id="import-location"
                                value={text}
                                onChange={(event) => change(event.target.value)}
                                onKeyDown={(event) => {
                                    if (event.key === "Enter") {
                                        event.preventDefault();
                                        use();
                                    }
                                }}
                                placeholder={info.placeholder}
                                spellCheck={false}
                                autoComplete="off"
                                aria-invalid={relative || undefined}
                                aria-describedby="import-location-hint"
                                className="font-mono"
                            />
                            <p id="import-location-hint" className="text-sm text-muted-foreground">
                                {relative ? (
                                    <span className="text-destructive">
                                        Use an absolute path on the server, such as
                                        /srv/models/qwen3.
                                    </span>
                                ) : (
                                    info.hint
                                )}
                            </p>
                        </FormControl>
                    </FormRow>
                    {kind === "s3" && (
                        <ConnectionChoice
                            value={connection}
                            found={plan.found}
                            onChange={setConnection}
                        />
                    )}
                </FormRows>
                <div aria-live="polite" className="flex flex-col gap-3">
                    {noRoom && (
                        <ProblemBox
                            problem={{
                                title: "Not enough disk space",
                                detail: `It needs ${sizeText(size)} and ${sizeText(free ?? 0)} is free on the model files disk.`,
                                action: "Free up space there, or pick a smaller model.",
                            }}
                        />
                    )}
                    {plan.target.kind === "empty" ? (
                        relative ? null : (
                            <Prompt kind={kind} />
                        )
                    ) : (
                        <Result
                            kind={kind}
                            plan={plan}
                            hubAdd={Boolean(catalog?.hub_add_allowed)}
                            free={free}
                            accepted={accepted}
                            onAccepted={setAccepted}
                        />
                    )}
                </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t pt-3">
                <span className="text-sm text-muted-foreground">{footnote}</span>
                <span className="ml-auto flex items-center gap-2">
                    {onBack && (
                        <Button type="button" variant="ghost" onClick={onBack}>
                            <IconArrowLeft />
                            Your imports
                        </Button>
                    )}
                    <Button type="button" disabled={!usable} onClick={use}>
                        <IconDownload />
                        Import and use
                    </Button>
                </span>
            </div>
        </div>
    );
}
