import { InfoTip, Input, TagInput, Textarea } from "obp-ui";
import { api, unwrap } from "~/api/client";
import { MAX_TAGS, TAGS_HINT, editableTags, useDataTags } from "~/components/Tags";
import { splitTags } from "../models/dialogs";
import type { Described } from "./parts";

export type Details = { name: string; description: string; tags: string };

export function detailsOf(item: Described): Details {
    return { name: item.name, description: item.description, tags: editableTags(item.tags) };
}

export function described(details: Details): Described {
    return {
        name: details.name.trim(),
        description: details.description.trim(),
        tags: splitTags(details.tags),
    };
}

const SYSTEM_TAG = "minibrain:";

const TAG_CHARS = 64;

function normalTag(tag: string): string {
    const text = tag.split(/\s+/).filter(Boolean).join(" ");
    const colon = text.indexOf(":");
    if (colon < 0) {
        return text;
    }
    return `${text.slice(0, colon).trim().toLowerCase()}:${text.slice(colon + 1).trim()}`;
}

export function tagsProblem(text: string): string | null {
    const tags = splitTags(text).map(normalTag).filter(Boolean);
    for (const tag of tags) {
        if (tag.toLowerCase().startsWith(SYSTEM_TAG)) {
            return `Tags starting with ${SYSTEM_TAG} are set by minibrain`;
        }
        if (tag.length > TAG_CHARS) {
            return `A tag can be at most ${TAG_CHARS} characters`;
        }
        if (tag.startsWith(":") || tag.endsWith(":")) {
            return `A key:value tag needs both a key and a value: ${tag}`;
        }
    }
    const distinct = new Set(tags.map((tag) => tag.toLowerCase()));
    return distinct.size > MAX_TAGS ? `At most ${MAX_TAGS} tags` : null;
}

export function sameDetails(left: Details, right: Details): boolean {
    const [a, b] = [described(left), described(right)];
    return a.name === b.name && a.description === b.description && a.tags.join() === b.tags.join();
}

export function DetailsSections({
    details,
    problem,
    onChange,
}: {
    details: Details;
    problem: string | null;
    onChange: (details: Details) => void;
}) {
    const suggested = useDataTags();
    return (
        <>
            <section aria-label="Description" className="flex flex-col gap-3 border-b px-4 py-4">
                <h3 className="text-sm font-medium">
                    <label htmlFor="dataset-description">Description</label>
                </h3>
                <Textarea
                    id="dataset-description"
                    value={details.description}
                    maxLength={1000}
                    rows={3}
                    placeholder="What the rows are and what they are for"
                    onChange={(event) => onChange({ ...details, description: event.target.value })}
                />
            </section>
            <section aria-label="Tags" className="flex flex-col gap-3 border-b px-4 py-4">
                <h3 className="flex items-center gap-1.5 text-sm font-medium">
                    <label htmlFor="dataset-tags">Tags</label>
                    <InfoTip label="About tags">{TAGS_HINT}</InfoTip>
                </h3>
                <TagInput
                    id="dataset-tags"
                    invalid={Boolean(problem)}
                    aria-describedby={problem ? "dataset-tags-problem" : undefined}
                    value={splitTags(details.tags)}
                    suggestions={suggested}
                    max={MAX_TAGS}
                    onValueChange={(next) => onChange({ ...details, tags: next.join(", ") })}
                />
                {problem && (
                    <span id="dataset-tags-problem" className="text-sm text-destructive">
                        {problem}
                    </span>
                )}
            </section>
        </>
    );
}

export function TitleField({
    name,
    placeholder,
    problem,
    onChange,
}: {
    name: string;
    placeholder: string;
    problem: string | null;
    onChange: (name: string) => void;
}) {
    return (
        <span className="flex min-w-0 items-center gap-2">
            <Input
                id="dataset-name"
                aria-label="Dataset name"
                value={name}
                maxLength={80}
                placeholder={placeholder}
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? "dataset-name-problem" : undefined}
                onChange={(event) => onChange(event.target.value)}
                className="field-sizing-content max-w-[32rem] min-w-32 border-transparent bg-transparent text-lg font-semibold hover:border-input focus-visible:border-ring"
            />
            {problem && (
                <span
                    id="dataset-name-problem"
                    className="shrink-0 whitespace-nowrap text-sm text-destructive"
                >
                    {problem}
                </span>
            )}
        </span>
    );
}

export function patchDetails(slug: string, details: Described) {
    return unwrap(api.PATCH("/api/datasets/{slug}", { params: { path: { slug } }, body: details }));
}
