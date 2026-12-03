import { Input, Textarea } from "obp-ui";
import type { ReactNode } from "react";
import { api, unwrap } from "~/api/client";
import { FORM_ROW_GAP, FormControl, FormRow, FormRows } from "~/components/FormRows";
import { TAGS_HINT, editableTags } from "~/components/Tags";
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

const MAX_TAGS = 20;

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

export function DetailsForm({
    details,
    note,
    problem,
    onChange,
}: {
    details: Details;
    note: ReactNode;
    problem: string | null;
    onChange: (details: Details) => void;
}) {
    return (
        <div className={`flex flex-col ${FORM_ROW_GAP}`}>
            <p className="text-sm text-muted-foreground">{note}</p>
            <FormRows labels="narrow">
                <FormRow id="dataset-description" label="Description" align="start">
                    <FormControl width="wide">
                        <Textarea
                            id="dataset-description"
                            value={details.description}
                            maxLength={1000}
                            rows={4}
                            onChange={(event) =>
                                onChange({ ...details, description: event.target.value })
                            }
                        />
                    </FormControl>
                </FormRow>
                <FormRow id="dataset-tags" label="Tags" tip={TAGS_HINT} align="start">
                    <FormControl width="wide">
                        <Input
                            id="dataset-tags"
                            aria-invalid={problem ? true : undefined}
                            aria-describedby={problem ? "dataset-tags-problem" : undefined}
                            value={details.tags}
                            onChange={(event) => onChange({ ...details, tags: event.target.value })}
                        />
                        {problem && (
                            <span id="dataset-tags-problem" className="text-sm text-destructive">
                                {problem}
                            </span>
                        )}
                    </FormControl>
                </FormRow>
            </FormRows>
        </div>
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
        <span className="flex min-w-32 max-w-[32rem] flex-1 items-center gap-2">
            <Input
                id="dataset-name"
                aria-label="Dataset name"
                value={name}
                maxLength={80}
                placeholder={placeholder}
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? "dataset-name-problem" : undefined}
                onChange={(event) => onChange(event.target.value)}
                className="min-w-0 flex-1 border-transparent bg-transparent text-lg font-semibold hover:border-input focus-visible:border-ring"
            />
            {problem && (
                <span
                    id="dataset-name-problem"
                    className="max-w-48 shrink-0 truncate text-sm text-destructive"
                    title={problem}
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
