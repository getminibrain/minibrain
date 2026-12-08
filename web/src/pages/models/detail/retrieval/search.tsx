import { IconSearch } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Badge,
    Button,
    ChipInput,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    FileTypeIcon,
    HighlightText,
    Input,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import type { IndexHit } from "~/api/indexQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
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
                        {hit.access_groups.map((group) => (
                            <Badge key={group} variant="outline">
                                {group}
                            </Badge>
                        ))}
                    </span>
                    <Relevance hit={hit} />
                </div>
                <span className="truncate font-mono text-sm text-muted-foreground">
                    {placeOf(hit.location, hit.page)}
                </span>
                <p className="line-clamp-3 text-sm">
                    <HighlightText text={hit.text} query={words} />
                </p>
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
                {groups ? `No chunk matches for ${groups}.` : "No chunk matches."}
            </p>
        );
    }
    return (
        <div className="flex flex-col gap-3">
            <p className="text-sm text-muted-foreground">
                {`${hits.length === 1 ? "1 chunk" : `${hits.length} chunks`}${groups ? ` as ${groups}` : ""}, best first.`}
            </p>
            <ol className="flex flex-col divide-y">
                {hits.map((hit, position) => (
                    <Hit key={hit.chunk} hit={hit} number={position + 1} words={words} />
                ))}
            </ol>
        </div>
    );
}

export function SearchDialog({
    row,
    open,
    onOpenChange,
}: {
    row: ModelRow;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const [query, setQuery] = useState("");
    const [groups, setGroups] = useState<string[]>([]);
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
            search.mutate({ query, groups: groups.length ? groups : null });
        }
    };
    const asked = search.variables;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-3xl">
                <DialogHeader>
                    <DialogTitle>Try a search</DialogTitle>
                    <DialogDescription>
                        The chunks a request with this question gets, ranked by meaning and by
                        words.
                    </DialogDescription>
                </DialogHeader>
                <form onSubmit={submit} noValidate>
                    <FormRows labels="compact">
                        <FormRow id="index-query" label="Question">
                            <FormControl width="full">
                                <span className="flex gap-2">
                                    <Input
                                        id="index-query"
                                        value={query}
                                        onChange={(event) => setQuery(event.target.value)}
                                        placeholder="How many days of leave do staff get?"
                                        className="flex-1"
                                        autoFocus
                                    />
                                    <Button
                                        type="submit"
                                        disabled={!query.trim()}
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
                            label="As"
                            tip="Search as someone in these access groups, within what you may read. Empty searches as you."
                        >
                            <FormControl width="full">
                                <ChipInput
                                    id="index-groups"
                                    value={groups}
                                    onValueChange={setGroups}
                                    placeholder="You"
                                    className="max-h-24"
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                </form>
                <ErrorLine error={search.error} />
                <div className="min-h-0 flex-1 overflow-y-auto">
                    {search.data && asked ? (
                        <Results
                            hits={search.data.hits}
                            words={search.data.terms.join(" ")}
                            groups={asked.groups?.join(", ") ?? null}
                        />
                    ) : (
                        <p className="text-sm text-muted-foreground">
                            Ask what your users would ask.
                        </p>
                    )}
                </div>
            </DialogContent>
        </Dialog>
    );
}
