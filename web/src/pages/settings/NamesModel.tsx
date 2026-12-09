import { IconDownload } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Link,
    RadioCard,
    RadioCards,
} from "obp-ui";
import { useState } from "react";
import { api, unwrap } from "~/api/client";
import { dataKeys } from "~/api/dataQueries";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { errorMessage } from "~/components/Section";
import { SourceBadge } from "~/components/SourceBadge";
import { useCan } from "~/lib/access";
import { jobHref } from "~/lib/modelLinks";
import { bytes } from "~/lib/time";

export type NamesStatus = components["schemas"]["NamesStatus"];
type NamesChoice = components["schemas"]["NamesChoiceInfo"];

const LARGE = "en_core_web_lg";
const DOCS = "https://getminibrain.com/docs/guides/data#personal-data";
const ACTIVE = new Set(["queued", "running", "paused"]);

const CHOICE_DETAIL: Record<string, string> = {
    en_core_web_lg: "Finds the most names. Presidio's default.",
    en_core_web_sm: "Small and fast; misses more names.",
};

export function namesActive(names: NamesStatus | undefined): boolean {
    return Boolean(names?.job && ACTIVE.has(names.job.status));
}

export function NamesBadge({ names }: { names: NamesStatus }) {
    if (names.model) {
        return (
            <Badge variant="success" className="font-mono">
                {names.model}
            </Badge>
        );
    }
    if (namesActive(names)) {
        return <Badge variant="info">Downloading</Badge>;
    }
    return names.off ? (
        <Badge variant="neutral">Off</Badge>
    ) : (
        <Badge variant="warning">Not set up</Badge>
    );
}

export function namesLine(names: NamesStatus): string {
    const job = names.job;
    if (job && ACTIVE.has(job.status)) {
        return `Downloading ${job.model} · ${Math.round(job.progress * 100)}%.`;
    }
    if (job?.status === "failed") {
        return `${job.model} did not download: ${job.error ?? "the job failed"}.`;
    }
    if (names.off) {
        return "MINIBRAIN_PII_MODEL=none: names and places are not found or scrubbed.";
    }
    if (names.model) {
        const version = names.version ? ` ${names.version}` : "";
        return names.source === "environment"
            ? `spaCy${version} from MINIBRAIN_PII_MODEL, in ${names.path}.`
            : `spaCy${version}, in ${names.path}.`;
    }
    if (names.environment) {
        return `MINIBRAIN_PII_MODEL=${names.environment} holds no spaCy model: names and places are not scrubbed.`;
    }
    return "None: names and places are not found or scrubbed. Emails, phones, cards and IBANs still are.";
}

function ChoiceCard({ choice }: { choice: NamesChoice }) {
    return (
        <RadioCard
            value={choice.name}
            title={<span className="font-mono">{choice.name}</span>}
            badge={
                choice.downloaded ? (
                    <Badge variant="success">Downloaded</Badge>
                ) : choice.recommended ? (
                    <Badge variant="info">Recommended</Badge>
                ) : undefined
            }
            description={`${bytes(choice.size_bytes)} · ${CHOICE_DETAIL[choice.name] ?? ""}`}
        />
    );
}

function DownloadDialog({
    names,
    open,
    onOpenChange,
}: {
    names: NamesStatus;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const client = useQueryClient();
    const [picked, setPicked] = useState(LARGE);
    const download = useMutation({
        mutationFn: (model: string) =>
            unwrap(
                api.POST("/api/settings/data/names-model", {
                    body: { model: model as "en_core_web_lg" | "en_core_web_sm" },
                }),
            ),
        onSuccess: async () => {
            await Promise.all([
                client.invalidateQueries({ queryKey: dataKeys.settings }),
                client.invalidateQueries({ queryKey: ["system", "install"] }),
                client.invalidateQueries({ queryKey: ["jobs"] }),
            ]);
            onOpenChange(false);
        },
    });
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <DialogHeader>
                    <DialogTitle>Download a names model</DialogTitle>
                    <DialogDescription>
                        Presidio finds names and places with a spaCy model. It downloads from
                        Hugging Face as a job.
                    </DialogDescription>
                </DialogHeader>
                <RadioCards
                    aria-label="Names model"
                    value={picked}
                    onValueChange={(value) => setPicked(String(value))}
                    className="sm:grid-cols-1"
                >
                    {names.choices.map((choice) => (
                        <ChoiceCard key={choice.name} choice={choice} />
                    ))}
                </RadioCards>
                <p className="text-sm text-muted-foreground">
                    {"Air-gapped? Copy the model's folder into "}
                    <span className="font-mono break-all">{names.folder}</span>
                    {". "}
                    <a
                        href={DOCS}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-primary hover:underline"
                    >
                        Docs
                    </a>
                </p>
                {download.error ? (
                    <p className="text-destructive">{errorMessage(download.error)}</p>
                ) : null}
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        loading={download.isPending}
                        disabled={names.offline}
                        onClick={() => download.mutate(picked)}
                    >
                        <IconDownload />
                        Download
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function NamesModelControl({ names }: { names: NamesStatus }) {
    const can = useCan();
    const [open, setOpen] = useState(false);
    const job = names.job;
    if (names.off || names.source === "environment") {
        return (
            <div className="flex items-center gap-2">
                <SourceBadge source="environment" />
                <NamesBadge names={names} />
            </div>
        );
    }
    return (
        <div className="flex items-center gap-2">
            {job && ACTIVE.has(job.status) ? (
                <Link href={jobHref({ id: job.id, kind: "names_model" })} className="flex">
                    <NamesBadge names={names} />
                </Link>
            ) : (
                <NamesBadge names={names} />
            )}
            {can.admin && !namesActive(names) && (
                <Button variant="outline" onClick={() => setOpen(true)}>
                    <IconDownload />
                    {names.model ? "Download another" : "Download"}
                </Button>
            )}
            <DownloadDialog names={names} open={open} onOpenChange={setOpen} />
        </div>
    );
}

export function NamesLine({ names }: { names: NamesStatus }) {
    return <ConfigText text={namesLine(names)} />;
}
