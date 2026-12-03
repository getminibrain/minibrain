import { Busy } from "obp-ui";
import { useState } from "react";
import type { ModelRow } from "~/api/client";
import { useIndex } from "~/api/indexQueries";
import { SectionError } from "~/components/ErrorState";
import { PanelColumns, PanelSections, SkeletonPanel } from "~/components/Section";
import { SkeletonCards, SkeletonFacts, SkeletonRows, SkeletonStats } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { AddSourceDialog } from "./addSource";
import { AnswersSection } from "./answers";
import { DocumentsSection } from "./documents";
import { IndexOverview } from "./overview";
import { SearchSection } from "./search";
import { SourcesSection } from "./sources";

function IndexSkeleton() {
    return (
        <Busy label="Loading the index">
            <PanelSections>
                <SkeletonPanel>
                    <SkeletonStats count={4} className="justify-between" />
                </SkeletonPanel>
                <SkeletonCards count={2} className="xl:grid-cols-2" />
                <PanelColumns>
                    <SkeletonPanel>
                        <SkeletonFacts rows={4} />
                    </SkeletonPanel>
                    <SkeletonPanel>
                        <SkeletonFacts rows={2} />
                    </SkeletonPanel>
                </PanelColumns>
                <SkeletonPanel flush>
                    <SkeletonRows rows={4} lines={2} columns={["icon", "fill", "w-24"]} />
                </SkeletonPanel>
            </PanelSections>
        </Busy>
    );
}

export function IndexTab({ row }: { row: ModelRow }) {
    const can = useCan();
    const index = useIndex(row.key);
    const [adding, setAdding] = useState(false);
    if (index.error && !index.data) {
        return <SectionError error={index.error} retry={index.refetch} />;
    }
    if (!index.data) {
        return <IndexSkeleton />;
    }
    const add = () => setAdding(true);
    return (
        <PanelSections>
            <IndexOverview row={row} index={index.data} onAdd={add} />
            <SourcesSection row={row} index={index.data} onAdd={add} />
            <PanelColumns>
                <AnswersSection row={row} index={index.data} />
                {can.build && <SearchSection row={row} index={index.data} />}
            </PanelColumns>
            {can.build && <DocumentsSection row={row} index={index.data} />}
            <AddSourceDialog
                slug={row.key}
                index={index.data}
                open={adding}
                onOpenChange={setAdding}
            />
        </PanelSections>
    );
}
