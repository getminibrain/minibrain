import { IconPackages } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { Button, useToast } from "obp-ui";
import { type CatalogEntry, api, unwrap } from "~/api/client";
import { useCatalog } from "~/api/queries";
import { errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { bytes } from "~/lib/time";
import { modelHref } from "../data/parts";
import { ReadLink } from "./AddModelSummary";
import { useModelsRefresh } from "./dialogs";

function useDemoDownload(): CatalogEntry | null {
    const can = useCan();
    const catalog = useCatalog();
    const entry = catalog.data?.entries.find((item) => item.id === catalog.data?.demo_base);
    if (!can.admin || !entry) {
        return null;
    }
    const here = entry.added.some(
        (added) => added.key === entry.id && added.availability.state !== "not_downloaded",
    );
    return here ? null : entry;
}

export function ModelsEmpty() {
    const refresh = useModelsRefresh();
    const router = useRouter();
    const toast = useToast();
    const download = useDemoDownload();
    const demo = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/demo", {
                    body: { accept_license: download !== null },
                }),
            ),
        onSuccess: async (created) => {
            await refresh();
            const rows = `${created.name}: ${created.dataset_version?.rows ?? 0} demo messages`;
            const scored =
                created.download_bytes === null
                    ? `Version 0 on ${created.base_name} is being scored`
                    : `Downloading ${created.base_name} (${bytes(created.download_bytes)}); version 0 is scored once it is here`;
            toast({
                title: "Demo model added",
                description: `${rows}. ${scored}. Its answers look like labels: open it to restrict them.`,
                tone: "success",
                action: {
                    label: "Open",
                    onClick: () => router.history.push(modelHref(created.slug)),
                },
            });
        },
        onError: (error) =>
            toast({
                title: "The demo was not added",
                description: errorMessage(error),
                tone: "destructive",
            }),
    });
    return (
        <div className="flex flex-col items-center gap-4 py-10">
            <IconPackages
                aria-hidden="true"
                className="size-10 text-muted-foreground"
                strokeWidth={1.5}
            />
            <div className="flex flex-col items-center gap-1">
                <h2 className="text-lg font-semibold">No models yet</h2>
                <p className="text-base text-muted-foreground">
                    Create a model from a base and your data, or try one with demo data.
                </p>
            </div>
            <Button
                type="button"
                variant="outline"
                loading={demo.isPending}
                onClick={() => demo.mutate()}
            >
                Try with demo data
            </Button>
            {download && (
                <p className="max-w-md text-center text-sm text-muted-foreground">
                    {`It downloads ${download.name} first, under the ${download.license_name}. Trying it accepts that licence for this install. `}
                    <ReadLink href={download.license_url} />
                </p>
            )}
        </div>
    );
}
