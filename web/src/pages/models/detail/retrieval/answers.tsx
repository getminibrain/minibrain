import {
    IconAdjustments,
    IconCircleOff,
    IconDeviceFloppy,
    IconSearch,
    IconShieldCheck,
    type TablerIcon,
} from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    NumberField,
    RadioCard,
    RadioCards,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { type FormEvent, useEffect, useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import {
    type IndexInfo,
    RETRIEVAL_HINTS,
    RETRIEVAL_LABELS,
    type RetrievalMode,
} from "~/api/indexQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, PanelSection } from "~/components/Section";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { useIndexChange } from "./shared";

const MODES: { mode: RetrievalMode; icon: TablerIcon }[] = [
    { mode: "off", icon: IconCircleOff },
    { mode: "on", icon: IconSearch },
    { mode: "required", icon: IconShieldCheck },
];

function isMode(value: unknown): value is RetrievalMode {
    return MODES.some((item) => item.mode === value);
}

function summary(mode: RetrievalMode, topK: number, budget: number): string {
    if (mode === "off") {
        return "Requests get nothing from the index; the model answers on its own.";
    }
    const chunks = topK === 1 ? "1 chunk" : `${count(topK)} chunks`;
    const gets = `Each request gets up to ${chunks}, ${count(budget)} tokens at most together`;
    return mode === "required" ? `${gets}, and no answer when none supports one.` : `${gets}.`;
}

export function AnswersSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const [mode, setMode] = useState<RetrievalMode>(index.retrieval);
    const [topK, setTopK] = useState(index.top_k);
    const [budget, setBudget] = useState(index.context_tokens);
    const [embedder, setEmbedder] = useState(index.embedder.key);
    useEffect(() => {
        setMode(index.retrieval);
        setTopK(index.top_k);
        setBudget(index.context_tokens);
        setEmbedder(index.embedder.key);
    }, [index.retrieval, index.top_k, index.context_tokens, index.embedder.key]);
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/index", {
                    params: { path: { name: row.key } },
                    body: { retrieval: mode, top_k: topK, context_tokens: budget, embedder },
                }),
            ),
        onSuccess: changed,
    });
    const dirty =
        mode !== index.retrieval ||
        topK !== index.top_k ||
        budget !== index.context_tokens ||
        embedder !== index.embedder.key;
    const choices = index.embedder.choices.some((item) => item.key === index.embedder.key)
        ? index.embedder.choices
        : [{ key: index.embedder.key, name: index.embedder.name }, ...index.embedder.choices];
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    return (
        <PanelSection
            icon={IconAdjustments}
            title="How it answers"
            description="What each request gets from the index."
        >
            <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                <RadioCards
                    aria-label="Retrieval"
                    value={mode}
                    disabled={!can.build}
                    onValueChange={(next) => isMode(next) && setMode(next)}
                    className="sm:grid-cols-3"
                >
                    {MODES.map(({ mode: item, icon: Icon }) => (
                        <RadioCard
                            key={item}
                            value={item}
                            icon={<Icon />}
                            title={RETRIEVAL_LABELS[item]}
                            description={RETRIEVAL_HINTS[item]}
                        />
                    ))}
                </RadioCards>
                <FormRows labels="narrow">
                    <FormRow id="index-top-k" label="Chunks" tip="The most chunks a request gets.">
                        <NumberField
                            id="index-top-k"
                            min={1}
                            max={20}
                            value={topK}
                            disabled={!can.build || mode === "off"}
                            onValueChange={(value) => setTopK(value ?? index.top_k)}
                        />
                    </FormRow>
                    <FormRow
                        id="index-budget"
                        label="Token budget"
                        tip="The most tokens the chunks may take together; a chunk that does not fit is skipped for a smaller one."
                    >
                        <NumberField
                            id="index-budget"
                            min={100}
                            max={32000}
                            step={100}
                            value={budget}
                            disabled={!can.build || mode === "off"}
                            onValueChange={(value) => setBudget(value ?? index.context_tokens)}
                        />
                    </FormRow>
                    <FormRow
                        id="index-embedder"
                        label="Embedding model"
                        tip="Runs on this install's CPU to embed documents and questions. A new one re-embeds every document on the next sync."
                    >
                        <FormControl width="text">
                            <Select
                                value={embedder}
                                disabled={!can.build}
                                onValueChange={(next) => setEmbedder(String(next))}
                            >
                                <SelectTrigger id="index-embedder">
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    {choices.map((item) => (
                                        <SelectItem key={item.key} value={item.key}>
                                            {item.name}
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </FormControl>
                    </FormRow>
                </FormRows>
                <p className="border-t pt-4 text-sm text-muted-foreground">
                    {summary(mode, topK, budget)}
                </p>
                <ErrorLine error={save.error} />
                {can.build && (
                    <div>
                        <Button type="submit" size="sm" disabled={!dirty} loading={save.isPending}>
                            <IconDeviceFloppy aria-hidden="true" />
                            Save
                        </Button>
                    </div>
                )}
            </form>
        </PanelSection>
    );
}
