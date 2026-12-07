import { Link } from "obp-ui";
import { ModelName } from "~/components/ModelName";
import { PublisherLogo } from "~/components/PublisherLogo";
import { modelPageHref } from "~/lib/modelLinks";

export function ModelCell({
    name,
    modelKey,
    publisher,
    deleted,
}: {
    name: string;
    modelKey?: string | null;
    publisher?: string | null;
    deleted?: boolean;
}) {
    const title = <ModelName name={name} deleted={deleted} className="truncate font-medium" />;
    return (
        <span className="flex min-w-0 items-center gap-2">
            <PublisherLogo
                publisher={publisher}
                name={name}
                modelKey={modelKey ?? undefined}
                size="sm"
            />
            {deleted || !modelKey ? (
                title
            ) : (
                <Link href={modelPageHref(modelKey)} className="min-w-0 truncate hover:underline">
                    {title}
                </Link>
            )}
        </span>
    );
}
