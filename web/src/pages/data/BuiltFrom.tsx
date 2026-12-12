import { Button } from "obp-ui";
import type { ReactNode } from "react";
import type { SourceSummary } from "~/api/client";
import { type Fact, Facts } from "~/components/Facts";
import type { EditorStep } from "./EditorBar";
import type { Draft } from "./draft";
import { type ColumnMapping, shapeOf } from "./mapping";

const SHAPE_WORDS = { pair: "Pairs", chat: "Chats", turns: "Messages" };

function Columns({ names }: { names: string[] }) {
    if (names.length === 0) {
        return <span className="text-muted-foreground">Not picked</span>;
    }
    return <span className="font-mono">{names.join(", ")}</span>;
}

function column(name: string | null | undefined): ReactNode {
    return <Columns names={name ? [name] : []} />;
}

function mappingFacts(mapping: ColumnMapping): Fact[] {
    const shape = shapeOf(mapping);
    if (shape === "chat") {
        return [["Conversation", column(mapping.messages)]];
    }
    if (shape === "turns") {
        const turns = mapping.turns;
        return [
            ["Conversation", column(turns?.conversation)],
            [
                "Role",
                turns?.role ? (
                    <span key="role">
                        <span className="font-mono">{turns.role}</span>
                        <span className="text-muted-foreground">
                            {` · ${turns.user || "?"} is the user, ${turns.assistant || "?"} the assistant`}
                        </span>
                    </span>
                ) : (
                    column(null)
                ),
            ],
            ["Text", column(turns?.content)],
            ["Order", column(turns?.order)],
        ];
    }
    return [
        ["Input", <Columns key="input" names={mapping.inputs} />],
        ...(mapping.context.length > 0
            ? [["Context", <Columns key="context" names={mapping.context} />] as Fact]
            : []),
        ["Answer", <Columns key="answer" names={mapping.answers} />],
    ];
}

function StepsFact({ steps, onOpen }: { steps: EditorStep[]; onOpen: () => void }) {
    const on = steps.filter((step) => step.active || step.tone === "destructive");
    return (
        <span className="flex flex-col items-start gap-0.5">
            {on.length === 0 ? (
                <span className="text-muted-foreground">None</span>
            ) : (
                on.flatMap((step) =>
                    step.summary.split(" · ").map((part) => (
                        <span
                            key={`${step.key}-${part}`}
                            className={step.tone === "destructive" ? "text-destructive" : undefined}
                        >
                            {part}
                        </span>
                    )),
                )
            )}
            <Button variant="link" size="sm" className="h-auto p-0 text-sm" onClick={onOpen}>
                {on.length === 0 ? "Add a step" : "Change the steps"}
            </Button>
        </span>
    );
}

export function BuiltFrom({
    draft,
    chosen,
    queried,
    steps,
    onSteps,
    note,
}: {
    draft: Draft;
    chosen: SourceSummary[];
    queried: SourceSummary[];
    steps: EditorStep[];
    onSteps: () => void;
    note?: ReactNode;
}) {
    const sql = draft.mode === "sql";
    const read = sql ? queried : chosen;
    const facts: Fact[] = [
        [
            sql ? "Reads" : "Source",
            read.length === 0 ? (
                <span key="read" className="text-muted-foreground">
                    {sql ? "No source in the query yet" : "Not picked"}
                </span>
            ) : (
                read.map((item) => item.name).join(", ")
            ),
        ],
        ...(sql
            ? [["Built with", "SQL"] as Fact]
            : [
                  ["Each row", SHAPE_WORDS[shapeOf(draft.mapping)]] as Fact,
                  ...(chosen.length > 0 ? mappingFacts(draft.mapping) : []),
              ]),
        ["Steps", <StepsFact key="steps" steps={steps} onOpen={onSteps} />],
    ];
    return (
        <section aria-label="Overview" className="flex flex-col gap-3 border-b px-4 py-4">
            <h3 className="text-sm font-medium">Overview</h3>
            <Facts items={facts} />
            {note && <p className="text-sm text-muted-foreground">{note}</p>}
        </section>
    );
}
