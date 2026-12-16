import { IconAlertTriangle } from "@tabler/icons-react";
import { DocsLink } from "~/components/DocsLink";
import { DOCS_URL } from "~/components/navigation";

const TERMS_DOCS = `${DOCS_URL}/build/distillation#provider-terms`;

export function TermsWarning({ text }: { text: string }) {
    return (
        <div
            role="note"
            className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2"
        >
            <IconAlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
            <p>
                {`${text} `}
                <DocsLink href={TERMS_DOCS} />
            </p>
        </div>
    );
}
