import {
    IconDatabasePlus,
    IconFlask,
    IconRocket,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import { Button, Link, Tip } from "obp-ui";
import { type ReactNode, useState } from "react";
import { usePerson } from "~/api/authQueries";
import { useCatalog, useDatasets } from "~/api/queries";
import { ErrorLine, PanelSection } from "~/components/Section";
import { useCan } from "~/lib/access";
import { type DemoBase, useAddDemo, useDemoBase } from "../data/AddDemoData";
import { ReadLink, licenceName } from "../models/AddModelSummary";
import type { HomeData } from "./data";

const DISMISSED = "minibrain:get-started:dismissed";
const NOTED = "minibrain:get-started:noted";

function useDismissal(person: number) {
    const dismissedKey = `${DISMISSED}:${window.location.host}:${person}`;
    const notedKey = `${NOTED}:${window.location.host}:${person}`;
    const [dismissed, setDismissed] = useState(
        () => window.localStorage.getItem(dismissedKey) === "1",
    );
    const [noted, setNoted] = useState(() => window.sessionStorage.getItem(notedKey) === "1");
    return {
        dismissed,
        noted,
        dismiss: () => {
            window.localStorage.setItem(dismissedKey, "1");
            window.sessionStorage.setItem(notedKey, "1");
            setDismissed(true);
            setNoted(true);
        },
    };
}

function StartCard({
    icon: Icon,
    title,
    text,
    note,
    children,
}: {
    icon: TablerIcon;
    title: string;
    text: string;
    note?: ReactNode;
    children: ReactNode;
}) {
    return (
        <article className="flex min-w-0 flex-col gap-4 rounded-lg border bg-card p-panel">
            <div className="flex min-w-0 flex-col gap-1">
                <h3 className="flex items-center gap-2 text-base font-semibold">
                    <Icon aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
                    {title}
                </h3>
                <p className="pl-7">{text}</p>
                {note && <p className="pl-7 text-sm text-muted-foreground">{note}</p>}
            </div>
            <div className="mt-auto flex flex-col gap-3 pl-7">{children}</div>
        </article>
    );
}

function baseNote(base: DemoBase | null, admin: boolean, loading: boolean): ReactNode {
    if (!base) {
        return loading ? "Checking the demo model's base…" : null;
    }
    const name = base.entry.name;
    const licence = licenceName(base.entry.license_name);
    if (base.here) {
        return `On ${name}, already on this install.`;
    }
    if (!admin) {
        return `An Admin must add the model, on ${name} (${licence}).`;
    }
    return (
        <>
            {`Downloads ${name} and accepts its ${licence}. `}
            <ReadLink href={base.entry.license_url} />
        </>
    );
}

function DemoCard() {
    const can = useCan();
    const catalog = useCatalog();
    const base = useDemoBase();
    const add = useAddDemo({ go: true });
    const blocked = base !== null && !base.here && !can.admin;
    const withModel = !blocked;
    return (
        <StartCard
            icon={IconFlask}
            title="Try the demo"
            text="A travel-support classifier with its data, scored in about 2 minutes."
            note={baseNote(base, can.admin, catalog.isLoading)}
        >
            <Button
                className="w-fit"
                loading={add.isPending}
                disabled={catalog.isLoading}
                onClick={() =>
                    add.mutate({
                        datasets: true,
                        large: false,
                        model: withModel,
                        accept_license: withModel && base !== null && !base.here,
                    })
                }
            >
                <IconFlask />
                {add.isPending
                    ? "Adding…"
                    : withModel
                      ? "Add the demo model and data"
                      : "Add the demo data"}
            </Button>
            <ErrorLine error={add.error} />
        </StartCard>
    );
}

function OwnDataCard() {
    return (
        <StartCard
            icon={IconDatabasePlus}
            title="Use your own data"
            text="Upload a CSV or JSON Lines file, or connect a database, then add a model."
        >
            <Button asChild variant="outline" className="w-fit">
                <Link href="/data?add=1">
                    <IconDatabasePlus />
                    Add data
                </Link>
            </Button>
        </StartCard>
    );
}

function ClosedNote() {
    return (
        <p className="text-sm text-muted-foreground">
            {
                "Get started is closed. To add the demo later, use Demo data and model… in the Add menu on "
            }
            <Link href="/data?add=1" className="text-primary hover:underline">
                Data
            </Link>
            {" or in More actions on "}
            <Link href="/models" className="text-primary hover:underline">
                Models
            </Link>
            .
        </p>
    );
}

function GetStartedFor({ person }: { person: number }) {
    const { dismissed, noted, dismiss } = useDismissal(person);
    if (dismissed) {
        return noted ? <ClosedNote /> : null;
    }
    return (
        <PanelSection
            bare
            icon={IconRocket}
            title="Get started"
            description="Shown until this install has data or a model."
            actions={
                <Tip tip="Dismiss">
                    <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={dismiss}>
                        <IconX />
                    </Button>
                </Tip>
            }
        >
            <div className="grid grid-cols-2 gap-panel-gap">
                <DemoCard />
                <OwnDataCard />
            </div>
        </PanelSection>
    );
}

export function GetStarted({ data }: { data: HomeData }) {
    const can = useCan();
    const person = usePerson();
    const datasets = useDatasets(can.build);
    const fresh = data.custom.data?.length === 0 && datasets.data?.length === 0;
    if (!can.build || !person || !fresh) {
        return null;
    }
    return <GetStartedFor key={person.id} person={person.id} />;
}
