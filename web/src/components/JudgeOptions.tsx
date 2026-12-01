import { IconDownload } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import { SelectGroup, SelectItem, SelectLabel, SelectSeparator } from "obp-ui";
import type { ModelRow } from "~/api/client";
import type { components } from "~/api/schema";
import { discoverModelHref } from "~/lib/modelsSearch";

type RecommendedJudge = components["schemas"]["RecommendedJudge"];

const DOWNLOAD = "download:";

export function judgeBases(rows: ModelRow[] | undefined, chosen: string | null | undefined) {
    return (rows ?? []).filter(
        (row) =>
            row.kind === "base" && (row.availability.state === "available" || row.key === chosen),
    );
}

function recommendedText(item: RecommendedJudge): string {
    const size = `${item.params_b.toFixed(1)}B`;
    if (item.downloading) {
        return `${size} · Downloading, open in Discover`;
    }
    return item.fit === "limited"
        ? `${size} · Tight fit · Download from Discover`
        : `${size} · Download from Discover`;
}

export function JudgeItems({
    bases,
    recommended,
}: {
    bases: ModelRow[];
    recommended: RecommendedJudge[];
}) {
    return (
        <>
            {bases.map((row) => (
                <SelectItem key={row.key} value={row.key}>
                    {row.name}
                </SelectItem>
            ))}
            {recommended.length > 0 && (
                <>
                    <SelectSeparator />
                    <SelectGroup>
                        <SelectLabel>Recommended, not downloaded</SelectLabel>
                        {recommended.map((item) => (
                            <SelectItem
                                key={item.id}
                                value={`${DOWNLOAD}${item.id}`}
                                icon={<IconDownload />}
                                description={recommendedText(item)}
                            >
                                {item.name}
                            </SelectItem>
                        ))}
                    </SelectGroup>
                </>
            )}
        </>
    );
}

export function useJudgePick(onPick: (value: string) => void): (value: string) => void {
    const router = useRouter();
    return (value) => {
        if (value.startsWith(DOWNLOAD)) {
            router.history.push(discoverModelHref(value.slice(DOWNLOAD.length)));
            return;
        }
        onPick(value);
    };
}
