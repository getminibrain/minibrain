import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    PickSelect,
    Textarea,
    useToast,
} from "obp-ui";
import { type FormEvent, useRef, useState } from "react";
import type { ModelDetail } from "~/api/client";
import { useSaveTestExample } from "~/api/feedbackQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { LabelChoicePicks, useLabelChoice } from "~/components/LabelPicks";
import { ErrorLine } from "~/components/Section";

type FoundExample = {
    input: string;
    output: string;
    version: number | null;
    response_id: string | null;
};

export function AddExampleDialog({
    detail,
    open,
    onOpenChange,
    found,
}: {
    detail: ModelDetail;
    open: boolean;
    onOpenChange: (open: boolean) => void;
    found?: FoundExample;
}) {
    const toast = useToast();
    const save = useSaveTestExample(detail.slug);
    const [input, setInput] = useState(found?.input ?? "");
    const [expected, setExpected] = useState("");
    const labels = detail.contract.labels ?? [];
    const suggesting = labels.length > 0 && found !== undefined;
    const picks = useRef<HTMLFieldSetElement>(null);
    const choice = useLabelChoice(
        detail.slug,
        found?.input ?? "",
        found?.output ?? null,
        setExpected,
        suggesting,
    );
    const close = () => {
        onOpenChange(false);
        setInput("");
        setExpected("");
        save.reset();
    };
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (!input.trim() || !expected.trim()) {
            return;
        }
        save.mutate(
            {
                messages: [{ role: "user", content: input.trim() }],
                expected: expected.trim(),
                output: found?.output ?? null,
                version: found?.version ?? null,
                response_id: found?.response_id ?? null,
            },
            {
                onSuccess: () => {
                    close();
                    toast({
                        title: "Test example added",
                        description: `It joins the held-out rows when the next version of ${detail.name} starts.`,
                        tone: "success",
                    });
                },
            },
        );
    };
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent
                className="sm:max-w-xl"
                initialFocus={suggesting ? picks : undefined}
                onKeyDown={suggesting ? choice.onKeyDown : undefined}
            >
                <form noValidate onSubmit={submit} className="flex flex-col gap-6">
                    <DialogHeader>
                        <DialogTitle>Add a test example</DialogTitle>
                        <DialogDescription>
                            {found
                                ? `A live answer of ${detail.name} that scored low. Write the answer it should give; the next version is scored on it.`
                                : `A message and the answer ${detail.name} should give. The next version is scored on it.`}
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow id="example-input" label="Message" align="start">
                            <Textarea
                                id="example-input"
                                rows={4}
                                value={input}
                                onChange={(event) => setInput(event.target.value)}
                            />
                        </FormRow>
                        <FormRow
                            id="example-expected"
                            label="Expected answer"
                            align={labels.length > 0 && !suggesting ? "center" : "start"}
                        >
                            {suggesting ? (
                                <FormControl width="full">
                                    <LabelChoicePicks
                                        id="example-expected"
                                        groupRef={picks}
                                        choice={choice}
                                        labels={labels}
                                        onPick={setExpected}
                                        value={expected}
                                    />
                                    <ErrorLine error={choice.error} />
                                </FormControl>
                            ) : labels.length > 0 ? (
                                <FormControl>
                                    <PickSelect
                                        id="example-expected"
                                        placeholder="Pick the right label"
                                        value={expected || null}
                                        options={labels.map((label) => ({ value: label, label }))}
                                        onChange={setExpected}
                                    />
                                </FormControl>
                            ) : (
                                <Textarea
                                    id="example-expected"
                                    rows={4}
                                    value={expected}
                                    onChange={(event) => setExpected(event.target.value)}
                                    className={
                                        detail.contract.kind === "json" ? "font-mono" : undefined
                                    }
                                />
                            )}
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={!input.trim() || !expected.trim()}
                            loading={save.isPending}
                        >
                            Add test example
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
