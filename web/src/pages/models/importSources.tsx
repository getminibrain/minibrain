import { InfoTip, ProviderLogo, Tabs, TabsList, TabsTrigger } from "obp-ui";
import { GroupIcon } from "../data/icons";

export type SourceKind = "hub" | "s3" | "folder";

type KindInfo = {
    kind: SourceKind;
    title: string;
    label: string;
    start: string;
    placeholder: string;
    hint: string;
};

const KINDS: KindInfo[] = [
    {
        kind: "hub",
        title: "Hugging Face",
        label: "Model id or link",
        start: "",
        placeholder: "Qwen/Qwen3-1.7B",
        hint: "An id or a huggingface.co link. Downloaded at a fixed revision; every file gets a SHA-256.",
    },
    {
        kind: "s3",
        title: "S3 or bucket",
        label: "S3 path",
        start: "s3://",
        placeholder: "s3://bucket/models/qwen3",
        hint: "A folder of model files in a bucket. Copied in; the bucket is left as it was.",
    },
    {
        kind: "folder",
        title: "Server folder",
        label: "Folder on the server",
        start: "",
        placeholder: "/srv/models/qwen3",
        hint: "An absolute path on the machine running minibrain, not on this computer. Copied in; the original is left as it was.",
    },
];

export const STARTS: Record<SourceKind, string> = { hub: "", s3: "s3://", folder: "" };

export function kindInfo(kind: SourceKind): KindInfo {
    return KINDS.find((item) => item.kind === kind) ?? KINDS[0];
}

export function detectKind(text: string): SourceKind | null {
    const value = text.trim();
    if (value.startsWith("s3://")) {
        return "s3";
    }
    if (value.startsWith("/") || value.startsWith("~")) {
        return "folder";
    }
    if (/huggingface\.co\//i.test(value) || /^[\w.-]+\/[\w.-]+$/.test(value)) {
        return "hub";
    }
    return null;
}

export function KindIcon({ kind, className }: { kind: SourceKind; className?: string }) {
    if (kind === "hub") {
        return <ProviderLogo id="huggingface" className={className} />;
    }
    return <GroupIcon group={kind} className={className} />;
}

function FormatHelp() {
    return (
        <p className="p-1.5 text-left text-pretty">
            Files must be in Hugging Face format: config.json, tokenizer files and .safetensors
            weights. Quantized weights, such as FP8 or GPTQ, serve but can't be fine-tuned. Every
            file gets a SHA-256 record, so the model can be verified and repaired later.
        </p>
    );
}

export function SourceChoice({
    kind,
    hubOff,
    onKind,
}: {
    kind: SourceKind;
    hubOff: string | null;
    onKind: (kind: SourceKind) => void;
}) {
    return (
        <div className="flex flex-col gap-label">
            <span className="flex items-center gap-1.5">
                <span id="import-source-label" className="font-medium">
                    Source
                </span>
                <InfoTip label="What can be imported">
                    <FormatHelp />
                </InfoTip>
            </span>
            <Tabs value={kind} onValueChange={(next) => onKind(next as SourceKind)}>
                <TabsList aria-labelledby="import-source-label" className="w-full sm:w-fit">
                    {KINDS.map((item) => (
                        <TabsTrigger
                            key={item.kind}
                            value={item.kind}
                            disabled={item.kind === "hub" && hubOff !== null}
                            className="px-2 sm:flex-none sm:px-3"
                        >
                            <KindIcon kind={item.kind} className="hidden size-4 sm:block" />
                            {item.title}
                        </TabsTrigger>
                    ))}
                </TabsList>
            </Tabs>
            {hubOff && (
                <p className="text-sm text-muted-foreground">{`Hugging Face is off: ${hubOff}`}</p>
            )}
        </div>
    );
}
