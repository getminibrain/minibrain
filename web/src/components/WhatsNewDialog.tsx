import { IconExternalLink } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
    Button,
    Card,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Markdown,
} from "obp-ui";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { SkeletonText } from "~/components/Skeletons";
import { GITHUB_URL, changelogUrl } from "~/components/navigation";

type WhatsNew = components["schemas"]["WhatsNew"];
type Highlight = components["schemas"]["WhatsNewHighlight"];
type Screenshot = components["schemas"]["WhatsNewScreenshot"];
type Section = components["schemas"]["WhatsNewSection"];

const SKELETON_ROWS = ["first", "second", "third"];
const RELEASED = new Intl.DateTimeFormat(undefined, { dateStyle: "long", timeZone: "UTC" });
const SECTION_WORDS: Record<string, [string, string]> = {
    Added: ["added", "added"],
    Changed: ["changed", "changed"],
    Fixed: ["fixed", "fixed"],
    "Breaking changes": ["breaking change", "breaking changes"],
    Security: ["security fix", "security fixes"],
};
const LIST = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

function useWhatsNew(open: boolean) {
    return useQuery({
        queryKey: ["whats-new"],
        queryFn: () => unwrap(api.GET("/api/system/whats-new")),
        enabled: open,
        staleTime: Number.POSITIVE_INFINITY,
    });
}

function titleOf(version: string | null | undefined): string {
    return version ? `What's new in v${version}` : "What's new";
}

function describe(found: WhatsNew | undefined): string {
    if (found?.date) {
        return `Released ${RELEASED.format(new Date(found.date))}.`;
    }
    return "The highlights of the version this install runs.";
}

function counted({ section, count }: Section): string {
    const [one, many] = SECTION_WORDS[section] ?? [section.toLowerCase(), section.toLowerCase()];
    return `${count} ${count === 1 ? one : many}`;
}

function Loading() {
    return (
        <SkeletonText
            label="Loading the release notes"
            lines={SKELETON_ROWS.length}
            className="gap-3"
        />
    );
}

function ThemedScreenshot({ screenshot }: { screenshot: Screenshot }) {
    const shared = "aspect-[4/3] w-full object-cover object-left-top";
    return (
        <div className="shrink-0 border-b bg-background sm:w-80 sm:border-r sm:border-b-0">
            <img
                src={screenshot.light}
                alt={screenshot.alt}
                loading="lazy"
                className={`${shared} dark:hidden`}
            />
            <img
                src={screenshot.dark}
                alt={screenshot.alt}
                loading="lazy"
                className={`${shared} hidden dark:block`}
            />
        </div>
    );
}

function HighlightCard({ highlight }: { highlight: Highlight }) {
    return (
        <li>
            <Card className="gap-0 overflow-hidden py-0 sm:flex-row">
                {highlight.screenshot && <ThemedScreenshot screenshot={highlight.screenshot} />}
                <div className="flex flex-col gap-2 p-panel-gap">
                    {highlight.title && (
                        <h3 className="text-base font-medium">{highlight.title}</h3>
                    )}
                    <Markdown
                        content={highlight.text}
                        className="break-words text-muted-foreground"
                    />
                </div>
            </Card>
        </li>
    );
}

function UntitledHighlights({ highlights }: { highlights: Highlight[] }) {
    return (
        <ul className="flex list-disc flex-col gap-3 pl-5 marker:text-faint">
            {highlights.map((item) => (
                <li key={item.text}>
                    <Markdown content={item.text} className="break-words" />
                </li>
            ))}
        </ul>
    );
}

function Highlights({ found }: { found: WhatsNew }) {
    if (found.highlights.length === 0) {
        return <p>The notes for this version are not in the changelog it came with.</p>;
    }
    const titled = found.highlights.some((item) => item.title);
    return (
        <div className="flex flex-col gap-4">
            {found.summary && <Markdown content={found.summary} />}
            {titled ? (
                <ul className="flex flex-col gap-3">
                    {found.highlights.map((item) => (
                        <HighlightCard key={item.title ?? item.text} highlight={item} />
                    ))}
                </ul>
            ) : (
                <UntitledHighlights highlights={found.highlights} />
            )}
        </div>
    );
}

function ChangelogLink({ version, label }: { version: string | null | undefined; label: string }) {
    return (
        <a
            href={changelogUrl(version)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex w-fit items-center gap-1 text-primary hover:underline"
        >
            {label}
            <IconExternalLink aria-label="opens in a new tab" className="size-3.5" />
        </a>
    );
}

function AlsoInThisRelease({
    sections,
    version,
}: {
    sections: Section[];
    version: string | null | undefined;
}) {
    if (sections.length === 0) {
        return <ChangelogLink version={version} label="Read all release notes" />;
    }
    return (
        <p className="text-sm text-muted-foreground">
            {`Also in this release: ${LIST.format(sections.map(counted))}. `}
            <ChangelogLink version={version} label="Full changelog" />
        </p>
    );
}

function StarLine() {
    return (
        <p className="text-sm text-muted-foreground">
            {"If minibrain is useful to you, a ⭐ on "}
            <a
                href={GITHUB_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="underline underline-offset-2 hover:text-foreground"
            >
                GitHub
            </a>
            {" helps others find it."}
        </p>
    );
}

export function WhatsNewDialog({
    open,
    onOpenChange,
    version,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    version: string | null | undefined;
}) {
    const query = useWhatsNew(open);
    const found = query.data;
    const shown = found?.version ?? version;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-3xl">
                <DialogHeader>
                    <DialogTitle>{titleOf(shown)}</DialogTitle>
                    <DialogDescription>{describe(found)}</DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-panel-gap">
                    {query.error ? (
                        <ErrorLine error={query.error} onRetry={query.refetch} />
                    ) : found ? (
                        <Highlights found={found} />
                    ) : (
                        <Loading />
                    )}
                    <AlsoInThisRelease sections={found?.sections ?? []} version={shown} />
                </div>
                <DialogFooter className="sm:items-center sm:justify-between">
                    <StarLine />
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Close
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
