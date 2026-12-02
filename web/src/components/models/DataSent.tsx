import { IconWorldUpload } from "@tabler/icons-react";
import { Badge, Link, Popover, PopoverContent, PopoverTrigger, cn } from "obp-ui";
import { useState } from "react";
import type { components } from "~/api/schema";
import { count, dateTime } from "~/lib/format";
import { JOBS_PATH } from "~/lib/modelLinks";

type DataSent = components["schemas"]["DataSent"];

const RUN_KINDS: Record<DataSent["kind"], string> = {
    reference: "Reference model",
    labelling: "Labelling by",
};

export function sentTitle(sent: DataSent[]): string | null {
    const places = [...new Set(sent.map((item) => item.destination))];
    if (places.length === 0) {
        return null;
    }
    if (places.length <= 2) {
        return `Data sent to ${places.join(" and ")}`;
    }
    return `Data sent to ${count(places.length)} providers`;
}

function SentRun({ item }: { item: DataSent }) {
    return (
        <li className="flex flex-col gap-0.5">
            <span className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate">{`${RUN_KINDS[item.kind]} ${item.name}`}</span>
                {item.job !== null && (
                    <Link
                        href={`${JOBS_PATH}/${item.job}`}
                        className="shrink-0 text-sm text-primary tabular-nums hover:underline"
                    >
                        {`Job #${item.job}`}
                    </Link>
                )}
            </span>
            <span className="text-sm text-muted-foreground tabular-nums">
                {`${item.destination} · ${count(item.rows)} ${item.rows === 1 ? "row" : "rows"} · ${dateTime(item.at)}`}
            </span>
        </li>
    );
}

export function DataSentMark({ sent, className }: { sent: DataSent[]; className?: string }) {
    const [open, setOpen] = useState(false);
    const title = sentTitle(sent);
    if (!title) {
        return null;
    }
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger
                openOnHover
                delay={150}
                nativeButton={false}
                render={
                    <Badge
                        variant="warning"
                        tabIndex={0}
                        className={cn("cursor-default", className)}
                        onFocus={() => setOpen(true)}
                    />
                }
            >
                <IconWorldUpload aria-hidden="true" />
                <span className="truncate">{title}</span>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-80" initialFocus={false} finalFocus={false}>
                <div className="flex flex-col gap-3">
                    <span className="text-sm text-muted-foreground">
                        These runs sent the model's rows to a provider outside your network.
                    </span>
                    <ul className="flex flex-col gap-2">
                        {sent.map((item) => (
                            <SentRun key={`${item.kind}-${item.at}-${item.job}`} item={item} />
                        ))}
                    </ul>
                </div>
            </PopoverContent>
        </Popover>
    );
}
