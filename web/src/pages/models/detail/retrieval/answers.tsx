import {
    IconCircleOff,
    IconDeviceFloppy,
    IconSearch,
    IconShieldCheck,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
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
import { ErrorLine } from "~/components/Section";
import { useIndexChange } from "./shared";

const MODES: { mode: RetrievalMode; icon: TablerIcon }[] = [
    { mode: "off", icon: IconCircleOff },
    { mode: "on", icon: IconSearch },
    { mode: "required", icon: IconShieldCheck },
];

function isMode(value: unknown): value is RetrievalMode {
    return MODES.some((item) => item.mode === value);
}

export function IndexSettingsDialog({
    row,
    index,
    open,
    onOpenChange,
}: {
    row: ModelRow;
    index: IndexInfo;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const changed = useIndexChange(row.key);
    const [mode, setMode] = useState<RetrievalMode>(index.retrieval);
    const [topK, setTopK] = useState(index.top_k);
    const [budget, setBudget] = useState(index.context_tokens);
    const [embedder, setEmbedder] = useState(index.embedder.key);
    useEffect(() => {
        if (open) {
            setMode(index.retrieval);
            setTopK(index.top_k);
            setBudget(index.context_tokens);
            setEmbedder(index.embedder.key);
        }
    }, [open, index.retrieval, index.top_k, index.context_tokens, index.embedder.key]);
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/index", {
                    params: { path: { name: row.key } },
                    body: { retrieval: mode, top_k: topK, context_tokens: budget, embedder },
                }),
            ),
        onSuccess: async (next) => {
            await changed(next);
            onOpenChange(false);
        },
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
    const close = () => {
        save.reset();
        onOpenChange(false);
    };
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form onSubmit={submit} className="contents" noValidate>
                    <DialogHeader>
                        <DialogTitle>Index settings</DialogTitle>
                        <DialogDescription>
                            What each request gets from the index.
                        </DialogDescription>
                    </DialogHeader>
                    <RadioCards
                        aria-label="Retrieval"
                        value={mode}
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
                    <FormRows labels="wide">
                        <FormRow
                            id="index-top-k"
                            label="Chunks"
                            tip="The most chunks a request gets."
                        >
                            <NumberField
                                id="index-top-k"
                                min={1}
                                max={20}
                                value={topK}
                                disabled={mode === "off"}
                                onValueChange={(value) => setTopK(value ?? index.top_k)}
                            />
                        </FormRow>
                        <FormRow
                            id="index-budget"
                            label="Token budget"
                            tip="The most tokens the chunks take together; a chunk that does not fit is skipped for a smaller one."
                        >
                            <NumberField
                                id="index-budget"
                                min={100}
                                max={32000}
                                step={100}
                                unit="tokens"
                                value={budget}
                                disabled={mode === "off"}
                                onValueChange={(value) => setBudget(value ?? index.context_tokens)}
                            />
                        </FormRow>
                        <FormRow
                            id="index-embedder"
                            label="Embedding model"
                            tip="Embeds documents and questions on this install's CPU. Another one embeds every document again at the next sync."
                        >
                            <FormControl width="text">
                                <Select
                                    value={embedder}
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
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button type="submit" disabled={!dirty} loading={save.isPending}>
                            <IconDeviceFloppy aria-hidden="true" />
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
