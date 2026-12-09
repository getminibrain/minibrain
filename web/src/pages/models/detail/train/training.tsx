import {
    IconAdjustmentsHorizontal,
    IconBolt,
    IconChevronDown,
    IconDiamond,
    IconScale,
    type TablerIcon,
} from "@tabler/icons-react";
import { Button, RadioCard, RadioCards, cn } from "obp-ui";
import type { ReactNode } from "react";
import { FormHint } from "~/components/FormRows";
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

function PresetCards({ run }: { run: TrainRun }) {
    return (
        <RadioCards
            value={run.level}
            onValueChange={(next) => run.choose(next as typeof run.level)}
            aria-label="Preset"
            className="@container grid-cols-2 @2xl:grid-cols-4"
        >
            {QUALITIES.map((item) => {
                const Icon = PRESET_ICONS[item.id];
                return (
                    <RadioCard
                        key={item.id}
                        value={item.id}
                        icon={<Icon />}
                        title={item.label}
                        description={presetText(item.id, run.method)}
                    >
                        <span className="text-muted-foreground tabular-nums">
                            {timeText(run.minutes[item.id])}
                        </span>
                    </RadioCard>
                );
            })}
            <RadioCard
                value="custom"
                icon={<IconAdjustmentsHorizontal />}
                title="Custom"
                description={CUSTOM_TEXT}
            />
        </RadioCards>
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

export function ParametersToggle({ run }: { run: TrainRun }) {
    return (
        <span className="flex items-center gap-3">
            <ResetChanges run={run} />
            <Button
                type="button"
                variant="outline"
                aria-expanded={run.open}
                onClick={() => run.setOpen(!run.open)}
            >
                <IconAdjustmentsHorizontal />
                {run.open ? "Hide parameters" : "Show parameters"}
                <IconChevronDown
                    aria-hidden="true"
                    className={cn(
                        "transition-transform duration-100 motion-reduce:transition-none",
                        run.open && "rotate-180",
                    )}
                />
            </Button>
        </span>
    );
}

export function TrainingBody({ run }: { run: TrainRun }) {
    return (
        <div className="flex flex-col gap-6">
            <PresetCards run={run} />
            {run.open && (
                <>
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
                </>
            )}
        </div>
    );
}
