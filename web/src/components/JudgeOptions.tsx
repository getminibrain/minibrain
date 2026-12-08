import { IconDownload } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import type { PickOption } from "obp-ui";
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

export function judgeOptions(
    first: PickOption,
    bases: ModelRow[],
    recommended: RecommendedJudge[],
): PickOption[] {
    return [
        first,
        ...bases.map((row) => ({ value: row.key, label: row.name })),
        ...recommended.map((item) => ({
            value: `${DOWNLOAD}${item.id}`,
            label: item.name,
            icon: <IconDownload />,
            description: recommendedText(item),
            group: "Recommended, not downloaded",
        })),
    ];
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
