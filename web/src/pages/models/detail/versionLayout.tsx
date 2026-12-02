import { IconAlertTriangle, IconBook, IconInfoCircle, IconPrompt } from "@tabler/icons-react";
import { Button, CodeBlock, cn } from "obp-ui";
import type { PromptLayout, VersionInfo } from "~/api/client";
import { usePromptLayout } from "~/api/queries";
import { PanelSection } from "~/components/Section";
import { DOCS_URL } from "~/components/navigation";
import { Fact, FactList } from "./versionSummary";

const GUIDE = `${DOCS_URL}/guides/your-own-rag`;

type Change = NonNullable<PromptLayout["changed"]>;

function plural(count: number, word: string): string {
    return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function perMessage(layout: PromptLayout): string {
    const fewest = layout.fewest ?? 0;
    const most = layout.most ?? 0;
    return fewest === most
        ? `${plural(most, "passage")} a message`
        : `${fewest} to ${most} passages a message`;
}

function changeText(change: Change): { warn: boolean; text: string } {
    const since = `v${change.number}`;
    if (change.parts.includes("passages")) {
        return {
            warn: true,
            text: `${since} was trained without passages, so it reads them differently.`,
        };
    }
    if (change.parts.includes("message")) {
        return {
            warn: true,
            text: `The message layout changed since ${since}: update how your app lays out passages before you deploy this version.`,
        };
    }
    const what = change.parts.includes("system") ? "system prompt" : "example conversations";
    return {
        warn: false,
        text: `The ${what} changed since ${since}. minibrain adds it to every call, so your requests stay the same.`,
    };
}

function ChangeNote({ change }: { change: Change }) {
    const { warn, text } = changeText(change);
    const Icon = warn ? IconAlertTriangle : IconInfoCircle;
    return (
        <p
            className={cn(
                "flex items-center gap-2 border-b px-panel py-3 text-sm",
                warn ? "text-warning" : "text-muted-foreground",
            )}
        >
            <Icon aria-hidden="true" className="size-4 shrink-0" />
            {text}
        </p>
    );
}

function LayoutFacts({ layout }: { layout: PromptLayout }) {
    const titles = (layout.titles ?? []).map((item) => item.title).join(", ");
    const shots = layout.shots ?? 0;
    return (
        <FactList>
            <Fact label="Passages">In the user message, after the question</Fact>
            <Fact label="Header">
                <span className="font-mono text-sm">Sources:</span>
                <span className="text-muted-foreground">after a blank line</span>
            </Fact>
            <Fact label="Each one">
                <span className="font-mono text-sm">[n] title</span>
                <span className="text-muted-foreground">then its text below</span>
            </Fact>
            <Fact label="Between">A blank line</Fact>
            <Fact label="In training">
                <span className="tabular-nums">{perMessage(layout)}</span>
            </Fact>
            {titles && (
                <Fact label="Titles">
                    <span className="truncate" title={titles}>
                        {titles}
                    </span>
                </Fact>
            )}
            <Fact label="System prompt">Added by minibrain; one you send is dropped</Fact>
            {shots > 0 && (
                <Fact label="Examples">
                    <span className="tabular-nums">{`${plural(shots, "conversation")} before yours`}</span>
                </Fact>
            )}
        </FactList>
    );
}

export function PromptLayoutSection({ slug, version }: { slug: string; version: VersionInfo }) {
    const layout = usePromptLayout(slug, version.number).data;
    if (!layout?.passages || !layout.message || !layout.request) {
        return null;
    }
    return (
        <PanelSection
            icon={IconPrompt}
            title="Prompt layout"
            description={`How v${version.number} read the passages in its data. Send passages from your own retrieval the same way.`}
            actions={
                <Button variant="outline" size="sm" asChild>
                    <a href={GUIDE} target="_blank" rel="noopener noreferrer">
                        <IconBook aria-hidden="true" />
                        Your own RAG
                    </a>
                </Button>
            }
            flush
        >
            {layout.changed && <ChangeNote change={layout.changed} />}
            <div className="grid grid-cols-2 divide-x">
                <LayoutFacts layout={layout} />
                <div className="min-w-0 p-panel">
                    <CodeBlock
                        code={layout.message}
                        title="User message"
                        copyLabel="Copy the message layout"
                        wrap
                    />
                </div>
            </div>
            <div className="grid grid-cols-2 divide-x border-t">
                <div className="min-w-0 p-panel">
                    <CodeBlock
                        code={layout.system ?? "No system prompt"}
                        title="System prompt, added by minibrain"
                        copyLabel="Copy the system prompt"
                        copy={Boolean(layout.system)}
                        wrap
                    />
                </div>
                <div className="min-w-0 p-panel">
                    <CodeBlock
                        code={JSON.stringify(layout.request, null, 2)}
                        language="json"
                        title="POST /v1/chat/completions"
                        copyLabel="Copy the request body"
                        wrap
                    />
                </div>
            </div>
        </PanelSection>
    );
}
