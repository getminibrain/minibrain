import { IconArrowBackUp, IconCheck, IconSparkles, IconX } from "@tabler/icons-react";
import { Button, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "obp-ui";
import { usePresets } from "~/api/queries";
import type { Draft } from "./draft";
import { type MappingReason, listed, sameProposal } from "./mapping";

const BEST_FIT = "best";

const REASON_ROLES: Record<string, string> = {
    input: "Input",
    context: "Context",
    answer: "Answer",
    messages: "Messages",
    conversation: "Conversation",
    role: "Role",
    content: "Text",
    order: "Order",
    hold_out: "Held out",
};

export type ProposalActions = {
    busy: boolean;
    error: unknown;
    onPropose: (preset: string | null) => void;
    onAccept: () => void;
    onRestore: () => void;
    onDismiss: () => void;
};

function PresetSelect({
    value,
    found,
    disabled,
    onChange,
}: {
    value: string | null;
    found: string;
    disabled: boolean;
    onChange: (preset: string | null) => void;
}) {
    const presets = usePresets().data?.presets ?? [];
    const label = (key: string) => presets.find((item) => item.key === key)?.label ?? key;
    return (
        <Select
            value={value ?? BEST_FIT}
            disabled={disabled}
            onValueChange={(next) => onChange(next && next !== BEST_FIT ? String(next) : null)}
        >
            <SelectTrigger aria-label="Propose for" size="sm" className="w-52">
                <SelectValue>
                    {value === null ? `Best fit: ${label(found)}` : label(value)}
                </SelectValue>
            </SelectTrigger>
            <SelectContent>
                <SelectItem value={BEST_FIT} description="The preset the data looks like">
                    Best fit
                </SelectItem>
                {presets.map((item) => (
                    <SelectItem key={item.key} value={item.key} description={item.hint}>
                        {item.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function ReasonLine({ reason }: { reason: MappingReason }) {
    return (
        <>
            <dt className="text-muted-foreground">{REASON_ROLES[reason.role] ?? reason.role}</dt>
            <dd className="min-w-0">
                <span className="font-mono">{listed(reason.columns)}</span>
                <span className="text-muted-foreground"> · {reason.text}</span>
            </dd>
        </>
    );
}

export function ProposeButton({ actions }: { actions: ProposalActions }) {
    return (
        <Button
            variant="outline"
            size="sm"
            loading={actions.busy}
            onClick={() => actions.onPropose(null)}
        >
            <IconSparkles />
            Propose columns
        </Button>
    );
}

export function ProposalPanel({
    draft,
    actions,
}: {
    draft: Draft;
    actions: ProposalActions;
}) {
    const proposed = draft.proposed;
    if (!proposed) {
        return null;
    }
    const { found } = proposed;
    const fits = found.mapping !== null && found.mapping !== undefined;
    const changed = fits && !sameProposal(draft.mapping, proposed.mapping);
    return (
        <section
            aria-label="Proposed columns"
            className="flex flex-col gap-2 rounded-lg border px-4 py-3"
        >
            <div className="flex flex-wrap items-center gap-2">
                <IconSparkles className="size-4 text-muted-foreground" />
                <span className="font-medium">Proposed for</span>
                <PresetSelect
                    value={proposed.preset}
                    found={found.preset}
                    disabled={actions.busy}
                    onChange={actions.onPropose}
                />
                <span className="ml-auto flex items-center gap-1">
                    {fits &&
                        (changed ? (
                            <Button variant="outline" size="sm" onClick={actions.onRestore}>
                                <IconArrowBackUp />
                                Use proposal
                            </Button>
                        ) : (
                            <Button size="sm" onClick={actions.onAccept}>
                                <IconCheck />
                                Accept
                            </Button>
                        ))}
                    <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label="Hide the proposal"
                        onClick={actions.onDismiss}
                    >
                        <IconX />
                    </Button>
                </span>
            </div>
            {found.reasons.length > 0 && (
                <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1">
                    {found.reasons.map((reason) => (
                        <ReasonLine
                            key={`${reason.role}:${reason.columns.join()}`}
                            reason={reason}
                        />
                    ))}
                </dl>
            )}
            {(found.note || changed) && (
                <p className="text-sm text-muted-foreground">
                    {found.note ?? "You changed the proposed columns."}
                </p>
            )}
        </section>
    );
}
