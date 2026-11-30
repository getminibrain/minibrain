import { IconRefresh } from "@tabler/icons-react";
import { Button, Link } from "obp-ui";
import { useState } from "react";
import type { BaseModelDetail, ModelRow } from "~/api/client";
import { REBASES_PATH, useRebases } from "~/api/rebaseQueries";
import { PanelSection } from "~/components/Section";
import { Tip } from "../models/detail/header";
import { RebaseDialog } from "./RebaseDialog";
import { RebaseList } from "./RebasesPage";

function rebaseBlock(row: ModelRow, base: BaseModelDetail | undefined): string | null {
    if (row.teardown) {
        return row.teardown.label;
    }
    if (base && base.availability.state !== "available") {
        return `Rebase onto ${row.name} once its files are ready.`;
    }
    return null;
}

export function RebaseButton({ row, base }: { row: ModelRow; base: BaseModelDetail | undefined }) {
    const [open, setOpen] = useState(false);
    const blocked = rebaseBlock(row, base);
    return (
        <>
            <Tip tip={blocked}>
                <Button variant="outline" disabled={Boolean(blocked)} onClick={() => setOpen(true)}>
                    <IconRefresh />
                    Rebase models
                </Button>
            </Tip>
            <RebaseDialog open={open} onOpenChange={setOpen} base={row.key} />
        </>
    );
}

export function RebaseModelsButton() {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button variant="outline" onClick={() => setOpen(true)}>
                <IconRefresh />
                Rebase models
            </Button>
            <RebaseDialog open={open} onOpenChange={setOpen} />
        </>
    );
}

export function BaseRebases({ base }: { base: string }) {
    const found = useRebases(base);
    if (!found.data || found.data.length === 0) {
        return null;
    }
    return (
        <PanelSection
            icon={IconRefresh}
            title="Rebases"
            description="Custom models rebuilt on this base, each compared with the version it was rebuilt from."
            actions={
                <Link href={REBASES_PATH} className="text-sm text-primary hover:underline">
                    All rebases
                </Link>
            }
            flush
        >
            <RebaseList base={base} empty="No rebases onto this base yet." />
        </PanelSection>
    );
}
