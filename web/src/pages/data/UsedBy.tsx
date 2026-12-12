import { Link } from "obp-ui";
import type { ReactNode } from "react";

export type UsedItem = { key: string; name: string; href: string; icon: ReactNode };

export function DependentsList({ items }: { items: UsedItem[] }) {
    if (items.length === 0) {
        return null;
    }
    return (
        <div className="flex flex-col gap-1.5">
            <p className="text-sm font-medium">Used by</p>
            <ul className="flex max-h-56 flex-col divide-y overflow-y-auto rounded-lg border">
                {items.map((item) => (
                    <li key={item.key} className="flex h-9 items-center gap-2 px-3">
                        <span
                            aria-hidden="true"
                            className="flex shrink-0 text-muted-foreground [&_svg]:size-4"
                        >
                            {item.icon}
                        </span>
                        <Link href={item.href} className="min-w-0 flex-1 truncate hover:underline">
                            {item.name}
                        </Link>
                    </li>
                ))}
            </ul>
        </div>
    );
}
