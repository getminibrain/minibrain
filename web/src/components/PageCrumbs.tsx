import { IconChevronRight } from "@tabler/icons-react";
import { Link } from "obp-ui";
import { Fragment } from "react";

export type Crumb = { label: string; href?: string };

function parentsOf(items: Crumb[]): Crumb[] {
    return items.at(-1)?.href ? items : items.slice(0, -1);
}

export function PageCrumbs({ items }: { items: Crumb[] }) {
    const parents = parentsOf(items);
    if (parents.length === 0) {
        return null;
    }
    return (
        <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-sm">
            {parents.map((item, index) => (
                <Fragment key={item.label}>
                    {index > 0 && (
                        <IconChevronRight aria-hidden="true" className="size-3.5 text-faint" />
                    )}
                    {item.href ? (
                        <Link
                            href={item.href}
                            className="text-muted-foreground hover:text-foreground hover:underline"
                        >
                            {item.label}
                        </Link>
                    ) : (
                        <span className="text-muted-foreground">{item.label}</span>
                    )}
                </Fragment>
            ))}
        </nav>
    );
}
