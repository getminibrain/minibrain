import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Checkbox,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Input,
    Label,
    TagInput,
    Textarea,
} from "obp-ui";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { type ModelRow, api, succeed, unwrap } from "~/api/client";
import { keys } from "~/api/queries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { MAX_TAGS, TAGS_HINT, editableTags, useModelTags } from "~/components/Tags";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";

export function useModelsRefresh() {
    const queryClient = useQueryClient();
    return useCallback(
        () =>
            Promise.all([
                queryClient.invalidateQueries({ queryKey: keys.allModels }),
                queryClient.invalidateQueries({ queryKey: keys.catalog }),
                queryClient.invalidateQueries({ queryKey: keys.models }),
                queryClient.invalidateQueries({ queryKey: ["jobs"] }),
            ]),
        [queryClient],
    );
}

export function splitTags(text: string): string[] {
    return text
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean);
}

export function EditModelDialog({
    row,
    onOpenChange,
}: {
    row: ModelRow | null;
    onOpenChange: (open: boolean) => void;
}) {
    const refresh = useModelsRefresh();
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [tags, setTags] = useState<string[]>([]);
    const suggested = useModelTags();
    useEffect(() => {
        if (row) {
            setName(row.name);
            setDescription(row.description);
            setTags(splitTags(editableTags(row.tags)));
        }
    }, [row]);
    const save = useMutation({
        mutationFn: async () => {
            if (!row) {
                return;
            }
            const body = {
                name: name.trim(),
                description: description.trim(),
                tags,
            };
            await unwrap(
                api.PATCH("/api/models/{name}", { params: { path: { name: row.key } }, body }),
            );
        },
        onSuccess: async () => {
            await refresh();
            onOpenChange(false);
        },
    });
    useResetWhenOpened(row, save);
    return (
        <Dialog open={row !== null} onOpenChange={onOpenChange}>
            <DialogContent>
                <form
                    noValidate
                    onSubmit={(event) => {
                        event.preventDefault();
                        save.mutate();
                    }}
                    className="contents"
                >
                    <DialogHeader>
                        <DialogTitle>Edit {row?.name}</DialogTitle>
                        <DialogDescription>
                            Name, description and tags only; files and versions stay as they are.
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow id="edit-name" label="Name">
                            <Input
                                id="edit-name"
                                value={name}
                                onChange={(event) => setName(event.target.value)}
                            />
                        </FormRow>
                        <FormRow id="edit-description" label="Description" align="start">
                            <Textarea
                                id="edit-description"
                                value={description}
                                onChange={(event) => setDescription(event.target.value)}
                                rows={2}
                            />
                        </FormRow>
                        <FormRow id="edit-tags" label="Tags" align="start">
                            <FormControl width="full" hint={TAGS_HINT}>
                                <TagInput
                                    id="edit-tags"
                                    className="max-h-24"
                                    value={tags}
                                    suggestions={suggested}
                                    max={MAX_TAGS}
                                    onValueChange={setTags}
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button type="submit" disabled={!name.trim()} loading={save.isPending}>
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export type Confirmation = {
    title: string;
    description: ReactNode;
    confirmLabel: string;
    destructive?: boolean;
    acknowledge?: string;
    run: () => Promise<unknown>;
};

export function ConfirmAction({
    confirmation,
    onOpenChange,
}: {
    confirmation: Confirmation | null;
    onOpenChange: (open: boolean) => void;
}) {
    const [acknowledgedFor, setAcknowledgedFor] = useState<Confirmation | null>(null);
    const acknowledged = acknowledgedFor !== null && acknowledgedFor === confirmation;
    const action = useMutation({
        mutationFn: async () => confirmation?.run(),
        onSuccess: () => onOpenChange(false),
    });
    useResetWhenOpened(confirmation, action);
    const blocked = Boolean(confirmation?.acknowledge) && !acknowledged;
    return (
        <Dialog open={confirmation !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <DialogHeader>
                    <DialogTitle>{confirmation?.title}</DialogTitle>
                    <DialogDescription asChild>
                        <div className="flex flex-col gap-2">{confirmation?.description}</div>
                    </DialogDescription>
                </DialogHeader>
                {confirmation?.acknowledge && (
                    <Label className="flex items-center gap-2 font-normal">
                        <Checkbox
                            checked={acknowledged}
                            onCheckedChange={(value) =>
                                setAcknowledgedFor(value === true ? confirmation : null)
                            }
                        />
                        {confirmation.acknowledge}
                    </Label>
                )}
                <ErrorLine error={action.error} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant={confirmation?.destructive ? "destructive" : "default"}
                        onClick={() => action.mutate()}
                        disabled={blocked}
                        loading={action.isPending}
                    >
                        {confirmation?.confirmLabel}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export async function cancelJob(jobId: number): Promise<void> {
    await succeed(api.POST("/api/jobs/{job_id}/cancel", { params: { path: { job_id: jobId } } }));
}
