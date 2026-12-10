import { IconCubePlus, IconDots, IconFlask } from "@tabler/icons-react";
import { useParams, useRouter } from "@tanstack/react-router";
import {
    Button,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    Link,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { PageHeader } from "~/components/PageHeader";
import { Page } from "~/components/Section";
import { useCan } from "~/lib/access";
import { discoverModelHref, useModelsSearch } from "~/lib/modelsSearch";
import { useDemoDataDialog } from "./data/AddDemoData";
import { Discover } from "./models/Discover";
import { DiscoverSheet, useDiscoverPanel } from "./models/DiscoverSheet";
import { ModelsList, ModelsSearchBox } from "./models/list/ModelsList";
import { RebaseModelsButton } from "./rebases/RebaseButton";

function ModelsMenu() {
    const demo = useDemoDataDialog({ model: true });
    return (
        <>
            <DropdownMenu>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <DropdownMenuTrigger asChild>
                            <Button variant="outline" size="icon" aria-label="More actions">
                                <IconDots />
                            </Button>
                        </DropdownMenuTrigger>
                    </TooltipTrigger>
                    <TooltipContent>More actions</TooltipContent>
                </Tooltip>
                <DropdownMenuContent align="end" className="w-64">
                    <DropdownMenuItem onSelect={demo.open}>
                        <IconFlask />
                        Demo data and model…
                    </DropdownMenuItem>
                </DropdownMenuContent>
            </DropdownMenu>
            {demo.dialog}
        </>
    );
}

export function ModelsPage() {
    const can = useCan();
    return (
        <Page wide>
            <PageHeader
                title="Models"
                caption="Models available on this install."
                actions={
                    <>
                        <ModelsSearchBox />
                        {can.build && <RebaseModelsButton />}
                        {can.build && (
                            <Button asChild>
                                <Link href="/models/new">
                                    <IconCubePlus />
                                    Add model
                                </Link>
                            </Button>
                        )}
                        {can.build && <ModelsMenu />}
                    </>
                }
            />
            <ModelsList />
        </Page>
    );
}

export function DiscoverPage() {
    const router = useRouter();
    const { search, update } = useModelsSearch("/discover");
    const { id } = useParams({ strict: false }) as { id?: string };
    const panel = useDiscoverPanel(search, id);
    return (
        <Page wide>
            <PageHeader
                title="Discover"
                caption="Find supported models to download and run privately."
            />
            <Discover
                search={search}
                update={update}
                onOpen={panel.open}
                onImport={() => router.history.push("/models/new?source=import")}
            />
            <DiscoverSheet
                id={id}
                pool={search.pool}
                hrefOf={(target) => discoverModelHref(target, search)}
                onOpen={panel.open}
                onClose={panel.close}
            />
        </Page>
    );
}
