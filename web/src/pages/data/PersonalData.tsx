import type { components } from "~/api/schema";
import { count } from "~/lib/format";
import { kindLabel } from "./steps";

type CheckInfo = components["schemas"]["CheckInfo"];

function sentenceCase(text: string): string {
    return text.slice(0, 1).toUpperCase() + text.slice(1);
}

export function hasPersonalReport(check: CheckInfo): boolean {
    return check.check === "personal_data" && (check.entities?.length ?? 0) > 0;
}

export function PersonalDataReport({ check }: { check: CheckInfo }) {
    const entities = check.entities ?? [];
    const highlights = check.highlights ?? [];
    const labels = new Map(entities.map((item) => [item.entity, item.label]));
    return (
        <div className="flex flex-col gap-3">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2">
                {entities.map((item) => (
                    <div key={item.entity} className="flex min-w-0 flex-col">
                        <dt className="truncate">{kindLabel(item.entity)}</dt>
                        <dd className="text-sm text-muted-foreground tabular-nums">
                            {`${count(item.rows)} ${item.rows === 1 ? "row" : "rows"} · ${count(item.values)} found`}
                        </dd>
                    </div>
                ))}
            </dl>
            {highlights.length > 0 && (
                <ul aria-label="Rows with personal data" className="flex flex-col gap-1.5">
                    {highlights.map((parts, index) => (
                        <li
                            key={`${index}:${parts.map((part) => part.text).join("")}`}
                            className="line-clamp-2 text-sm break-words"
                        >
                            {parts.map((part, at) =>
                                part.entity ? (
                                    <mark
                                        key={`${at}:${part.text}`}
                                        title={sentenceCase(labels.get(part.entity) ?? part.entity)}
                                        className="rounded-sm bg-highlight px-0.5 text-foreground"
                                    >
                                        {part.text}
                                    </mark>
                                ) : (
                                    <span key={`${at}:${part.text}`}>{part.text}</span>
                                ),
                            )}
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
