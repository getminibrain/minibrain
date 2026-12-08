import {
    IconAdjustmentsHorizontal,
    IconBolt,
    IconChevronDown,
    IconDiamond,
    IconScale,
    type TablerIcon,
} from "@tabler/icons-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger, PickSelect, cn } from "obp-ui";
import type { ReactNode } from "react";
import { FormControl, FormHint, FormRow } from "~/components/FormRows";
import { NewTabIcon } from "~/components/NewTab";
import { DOCS_URL } from "~/components/navigation";
import { Advanced } from "./advanced";
import { timeText } from "./parts";
import { QUALITIES, presetText } from "./recipe";
import type { TrainRun } from "./useTrainRun";

const RECIPE_DOCS = `${DOCS_URL}/guides/training-recipes`;
const SPLITS_DOCS = `${DOCS_URL}/guides/data#splits`;

function DocsLink({ href, children }: { href: string; children: ReactNode }) {
    return (
        <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary hover:underline"
        >
            {children}
            <NewTabIcon force />
        </a>
    );
}

const PRESET_ICONS: Record<(typeof QUALITIES)[number]["id"], TablerIcon> = {
    fast: IconBolt,
    balanced: IconScale,
    quality: IconDiamond,
};

const CUSTOM_TEXT = "Set each parameter yourself";

function presetHint(run: TrainRun): string {
    if (run.level === "custom") {
        return CUSTOM_TEXT;
    }
    return `${presetText(run.level, run.method)} · ${timeText(run.minutes[run.level])}`;
}

function PresetSelect({ run }: { run: TrainRun }) {
    return (
        <PickSelect
            id="train-quality"
            compact
            menuClassName="min-w-80"
            value={run.level}
            onChange={(next) => run.choose(next as typeof run.level)}
            options={[
                ...QUALITIES.map((item) => {
                    const Icon = PRESET_ICONS[item.id];
                    return {
                        value: item.id,
                        label: item.label,
                        icon: <Icon />,
                        description: `${presetText(item.id, run.method)} · ${timeText(run.minutes[item.id])}`,
                    };
                }),
                {
                    value: "custom",
                    label: "Custom",
                    icon: <IconAdjustmentsHorizontal />,
                    description: CUSTOM_TEXT,
                    separated: true,
                },
            ]}
        />
    );
}

const TEXT_BUTTON =
    "inline-flex shrink-0 items-center gap-1 rounded-sm text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring";

function ResetChanges({ run }: { run: TrainRun }) {
    if (!run.custom || run.changed === 0) {
        return null;
    }
    return (
        <button
            type="button"
            className={cn(TEXT_BUTTON, "text-primary tabular-nums hover:underline")}
            onClick={run.reset}
        >
            {`${run.changed} changed · Reset`}
        </button>
    );
}

export function TrainingRow({ run }: { run: TrainRun }) {
    const label = run.open ? "Hide parameters" : "Show parameters";
    return (
        <Collapsible open={run.open} onOpenChange={run.setOpen} className="contents">
            <FormRow
                id="train-quality"
                label="Training"
                align="start"
                tip="A preset sets every training parameter; Custom lets you set each one."
            >
                <FormControl width="wide">
                    <PresetSelect run={run} />
                    <div className="flex min-w-0 items-center gap-3">
                        <span className="min-w-0 flex-1 truncate text-sm text-muted-foreground tabular-nums">
                            {presetHint(run)}
                        </span>
                        <ResetChanges run={run} />
                        <CollapsibleTrigger
                            chevron={false}
                            className={cn(
                                TEXT_BUTTON,
                                "cursor-pointer text-muted-foreground hover:text-foreground",
                            )}
                        >
                            {label}
                            <IconChevronDown
                                aria-hidden="true"
                                className={cn(
                                    "size-4 shrink-0 transition-transform duration-100 motion-reduce:transition-none",
                                    run.open && "rotate-180",
                                )}
                            />
                        </CollapsibleTrigger>
                    </div>
                </FormControl>
            </FormRow>
            <CollapsibleContent className="flex flex-col gap-6 sm:col-span-2">
                <Advanced
                    disabled={!run.custom}
                    recipe={run.recipe}
                    onChange={run.change}
                    plan={run.info}
                    available={run.available}
                    heldOut={run.heldOut}
                    issues={run.issues}
                    next={run.number}
                    machines={run.poolMachines}
                    method={run.method}
                />
                <FormHint>
                    {"The defaults and what each setting does: "}
                    <DocsLink href={RECIPE_DOCS}>Training recipes</DocsLink>
                    {". Which rows train and which only score: "}
                    <DocsLink href={SPLITS_DOCS}>Splits</DocsLink>.
                </FormHint>
            </CollapsibleContent>
        </Collapsible>
    );
}
