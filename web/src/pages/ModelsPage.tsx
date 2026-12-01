import { IconCubePlus } from "@tabler/icons-react";
import { useParams, useRouter } from "@tanstack/react-router";
import { Button, Link } from "obp-ui";
import { PageHeader } from "~/components/PageHeader";
import { Page } from "~/components/Section";
import { useCan } from "~/lib/access";
import { discoverModelHref, useModelsSearch } from "~/lib/modelsSearch";
import { Discover } from "./models/Discover";
import { DiscoverSheet, useDiscoverPanel } from "./models/DiscoverSheet";
import { ModelsList, ModelsSearchBox } from "./models/list/ModelsList";
import { RebaseModelsButton } from "./rebases/RebaseButton";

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
