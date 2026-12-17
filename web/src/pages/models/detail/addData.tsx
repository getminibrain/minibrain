import { IconDatabasePlus } from "@tabler/icons-react";
import { Button, Link } from "obp-ui";
import { modelDataHref } from "~/lib/modelLinks";

export function AddDataButton({ slug }: { slug: string }) {
    return (
        <Button variant="outline" asChild>
            <Link href={modelDataHref(slug)}>
                <IconDatabasePlus />
                Add data
            </Link>
        </Button>
    );
}

export function AddDataLink({ slug }: { slug: string }) {
    return (
        <Link
            href={modelDataHref(slug)}
            className="inline-flex items-center gap-1 font-medium whitespace-nowrap text-primary hover:underline"
        >
            <IconDatabasePlus aria-hidden="true" className="size-4 shrink-0" />
            Add data
        </Link>
    );
}
