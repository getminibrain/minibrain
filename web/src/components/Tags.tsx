import { Badge } from "obp-ui";
import { useDatasets, useModels, useSources } from "~/api/queries";
import { DEMO_TAG, DemoBadge } from "./DemoBadge";

const SYSTEM_TAG_PREFIX = "minibrain:";

export function isSystemTag(tag: string): boolean {
    return tag.toLowerCase().startsWith(SYSTEM_TAG_PREFIX);
}

export function editableTags(tags: string[]): string {
    return tags.filter((tag) => !isSystemTag(tag)).join(", ");
}

export const TAGS_HINT =
    "Enter or a comma adds a tag. Use key:value for structure, e.g. team:fraud.";

export const MAX_TAGS = 20;

function inUse(lists: ({ tags: string[] }[] | undefined)[]): string[] {
    const found = new Set<string>();
    for (const list of lists) {
        for (const item of list ?? []) {
            for (const tag of item.tags) {
                if (!isSystemTag(tag)) {
                    found.add(tag);
                }
            }
        }
    }
    return [...found].sort((left, right) => left.localeCompare(right));
}

export function useModelTags(): string[] {
    return inUse([useModels().data]);
}

export function useDataTags(): string[] {
    return inUse([useDatasets().data, useSources().data]);
}

export function tagText(tag: string): string {
    if (tag === DEMO_TAG) {
        return "Demo";
    }
    return isSystemTag(tag) ? tag.slice(SYSTEM_TAG_PREFIX.length) : tag;
}

function TagBadge({ tag }: { tag: string }) {
    if (tag === DEMO_TAG) {
        return <DemoBadge />;
    }
    if (isSystemTag(tag)) {
        return <Badge variant="neutral">{tag.slice(SYSTEM_TAG_PREFIX.length)}</Badge>;
    }
    const [key, value] = tag.includes(":")
        ? [tag.split(":")[0], tag.split(":").slice(1).join(":")]
        : [null, tag];
    return (
        <Badge variant="outline">
            {key && <span className="text-muted-foreground">{`${key}:`}</span>}
            {value}
        </Badge>
    );
}

export function Tags({ tags }: { tags: string[] }) {
    if (tags.length === 0) {
        return null;
    }
    return (
        <ul aria-label="Tags" className="flex flex-wrap gap-1.5">
            {tags.map((tag) => (
                <li key={tag}>
                    <TagBadge tag={tag} />
                </li>
            ))}
        </ul>
    );
}
