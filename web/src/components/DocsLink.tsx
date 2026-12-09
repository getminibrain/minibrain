import { IconBook } from "@tabler/icons-react";
import { cn } from "obp-ui";

export function DocsLink({ href, className }: { href: string; className?: string }) {
    return (
        <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className={cn("inline-flex items-center gap-1 text-primary hover:underline", className)}
        >
            <IconBook aria-hidden="true" className="size-3.5" />
            Docs
            <span className="sr-only">(opens in a new tab)</span>
        </a>
    );
}
