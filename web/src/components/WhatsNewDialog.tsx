import { IconExternalLink } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
    Button,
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

const SKELETON_ROWS = ["first", "second", "third"];
const RELEASED = new Intl.DateTimeFormat(undefined, { dateStyle: "long", timeZone: "UTC" });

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

function Loading() {
    return (
        <SkeletonText
            label="Loading the release notes"
            lines={SKELETON_ROWS.length}
            className="gap-3 pl-5"
        />
    );
}

function Highlights({ found }: { found: WhatsNew }) {
    if (found.highlights.length === 0) {
        return <p>The notes for this version are not in the changelog it came with.</p>;
    }
    return (
        <div className="flex flex-col gap-4">
            {found.summary && <Markdown content={found.summary} />}
            <ul className="flex list-disc flex-col gap-3 pl-5 marker:text-faint">
                {found.highlights.map((item) => (
                    <li key={item}>
                        <Markdown content={item} className="break-words" />
                    </li>
                ))}
            </ul>
        </div>
    );
}

function ReleaseNotesLink({ version }: { version: string | null | undefined }) {
    return (
        <a
            href={changelogUrl(version)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex w-fit items-center gap-1 text-primary hover:underline"
        >
            Read all release notes
            <IconExternalLink aria-label="opens in a new tab" className="size-3.5" />
        </a>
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
            <DialogContent className="sm:max-w-xl">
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
                    <ReleaseNotesLink version={shown} />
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
