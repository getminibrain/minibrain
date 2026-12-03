import { IconSearch } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Badge,
    Button,
    FileTypeIcon,
    HighlightText,
    Input,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import type { IndexHit, IndexInfo } from "~/api/indexQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, PanelSection } from "~/components/Section";
import { labelList } from "~/components/keys/KeyDialog";
import { placeOf } from "~/lib/citations";

function Relevance({ hit }: { hit: IndexHit }) {
    const found = [hit.similarity > 0 && "meaning", hit.lexical > 0 && "words"].filter(Boolean);
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="flex shrink-0 items-center gap-2 text-sm text-muted-foreground tabular-nums">
                    <span className="h-1.5 w-16 overflow-hidden rounded-full bg-muted">
                        <span
                            className="block h-full rounded-full bg-primary"
                            style={{ width: `${Math.round(hit.score * 100)}%` }}
                        />
                    </span>
                    {hit.score.toFixed(2)}
                </span>
            </TooltipTrigger>
            <TooltipContent>
                {`Found by ${found.join(" and ") || "meaning"}: meaning ${hit.similarity.toFixed(2)}, words ${hit.lexical.toFixed(2)}. 1.00 is first by both.`}
            </TooltipContent>
        </Tooltip>
    );
}

function Hit({ hit, number, words }: { hit: IndexHit; number: number; words: string }) {
    return (
        <li className="flex gap-3 py-3 first:pt-0 last:pb-0">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-md border text-sm font-medium tabular-nums">
                {number}
            </span>
            <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex items-center justify-between gap-3">
                    <span className="flex min-w-0 items-center gap-2">
                        <FileTypeIcon name={hit.location} className="size-4 shrink-0" />
                        <span className="truncate font-medium">{hit.title}</span>
                    </span>
                    <Relevance hit={hit} />
                </div>
                <span className="truncate font-mono text-sm text-muted-foreground">
                    {placeOf(hit.location, hit.page)}
                </span>
                <p className="line-clamp-3 text-sm">
                    <HighlightText text={hit.text} query={words} />
                </p>
                {hit.labels.length > 0 && (
                    <span className="flex flex-wrap gap-1">
                        {hit.labels.map((label) => (
                            <Badge key={label} variant="outline">
                                {label}
                            </Badge>
                        ))}
                    </span>
                )}
            </div>
        </li>
    );
}

function Results({
    hits,
    words,
    groups,
}: { hits: IndexHit[]; words: string; groups: string | null }) {
    if (hits.length === 0) {
        return (
            <p className="text-muted-foreground">
                {groups
                    ? `No chunk matches, or none is open to ${groups}.`
                    : "No chunk matches this question."}
            </p>
        );
    }
    return (
        <div className="flex flex-col gap-3">
            <p className="text-sm text-muted-foreground">
                {`${hits.length === 1 ? "1 chunk" : `${hits.length} chunks`} a request with this question gets${groups ? `, as ${groups}` : ""}, best first.`}
            </p>
            <ol className="flex flex-col divide-y">
                {hits.map((hit, position) => (
                    <Hit key={hit.chunk} hit={hit} number={position + 1} words={words} />
                ))}
            </ol>
        </div>
    );
}

export function SearchSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const [query, setQuery] = useState("");
    const [groups, setGroups] = useState("");
    const search = useMutation({
        mutationFn: (asked: { query: string; groups: string[] | null }) =>
            unwrap(
                api.POST("/api/models/{name}/index/search", {
                    params: { path: { name: row.key } },
                    body: asked,
                }),
            ),
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (query.trim()) {
            search.mutate({ query, groups: groups.trim() ? labelList(groups) : null });
        }
    };
    const ready = index.synced_at !== null && index.retrieval !== "off";
    const asked = search.variables;
    return (
        <PanelSection
            icon={IconSearch}
            title="Try a search"
            description="The chunks a question gets, ranked by meaning and by words."
        >
            <div className="flex flex-col gap-6">
                <form onSubmit={submit} noValidate>
                    <FormRows labels="narrow">
                        <FormRow id="index-query" label="Question">
                            <FormControl width="full">
                                <span className="flex gap-2">
                                    <Input
                                        id="index-query"
                                        value={query}
                                        onChange={(event) => setQuery(event.target.value)}
                                        placeholder="How many days of leave do staff get?"
                                        disabled={!ready}
                                        className="flex-1"
                                    />
                                    <Button
                                        type="submit"
                                        size="sm"
                                        disabled={!ready || !query.trim()}
                                        loading={search.isPending}
                                    >
                                        <IconSearch aria-hidden="true" />
                                        Search
                                    </Button>
                                </span>
                            </FormControl>
                        </FormRow>
                        <FormRow
                            id="index-groups"
                            label="As groups"
                            tip="Search as someone in these groups. Leave it empty to search every document."
                        >
                            <FormControl width="text">
                                <Input
                                    id="index-groups"
                                    value={groups}
                                    onChange={(event) => setGroups(event.target.value)}
                                    placeholder="Every document"
                                    disabled={!ready}
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                </form>
                <ErrorLine error={search.error} />
                {!ready ? (
                    <p className="text-sm text-muted-foreground">
                        {index.retrieval === "off"
                            ? "Retrieval is off. Turn it on under How it answers to search."
                            : "Sync the index to search it."}
                    </p>
                ) : search.data && asked ? (
                    <Results
                        hits={search.data.hits}
                        words={search.data.terms.join(" ")}
                        groups={asked.groups?.join(", ") ?? null}
                    />
                ) : (
                    <p className="text-sm text-muted-foreground">
                        Ask what your users would ask. The chunks show here, best first, with where
                        each came from.
                    </p>
                )}
            </div>
        </PanelSection>
    );
}
