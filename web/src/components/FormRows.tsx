import { CheckboxField, InfoTip, cn } from "obp-ui";
import { type ReactNode, createContext, useContext } from "react";

export const FORM_ROW_GAP = "gap-y-6";
export const FORM_GROUP_GAP = "gap-10";
const ROWS_GAP = "gap-y-label sm:gap-y-6";
const STACKED_ROW_END = "pb-4 sm:pb-0";
const LABEL_ALIGN = {
    center: "sm:self-center",
    start: "sm:self-start",
    card: "sm:self-start sm:pt-2.5",
} as const;
export const FORM_GROUP_RULE = "border-t pt-10 first:border-t-0 first:pt-0";

type LabelWidth = "wide" | "narrow" | "compact";

const COLUMNS: Record<LabelWidth, string> = {
    wide: "sm:grid-cols-[12rem_minmax(0,1fr)]",
    narrow: "sm:grid-cols-[9rem_minmax(0,1fr)] sm:gap-x-4",
    compact: "sm:grid-cols-[5rem_minmax(0,1fr)] sm:gap-x-4",
};

const Stacked = createContext(false);

export function StackedForms({ children }: { children: ReactNode }) {
    return <Stacked.Provider value={true}>{children}</Stacked.Provider>;
}

export function FormRows({
    labels = "wide",
    children,
}: {
    labels?: LabelWidth;
    children: ReactNode;
}) {
    const stacked = useContext(Stacked);
    return (
        <div
            className={cn(
                "grid grid-cols-1 gap-x-6",
                stacked ? "gap-y-label" : cn(ROWS_GAP, COLUMNS[labels]),
            )}
        >
            {children}
        </div>
    );
}

export function FormGroup({ children }: { children: ReactNode }) {
    return (
        <section className={FORM_GROUP_RULE}>
            <FormRows labels="narrow">{children}</FormRows>
        </section>
    );
}

export function FormHint({ children }: { children: ReactNode }) {
    return <p className="text-sm text-muted-foreground">{children}</p>;
}

export function FormError({ text }: { text: ReactNode | undefined }) {
    return text ? <p className="text-sm text-destructive">{text}</p> : null;
}

const CONTROL_WIDTHS = {
    select: "sm:max-w-sm",
    text: "sm:max-w-sm",
    short: "sm:max-w-64",
    wide: "sm:max-w-lg",
    full: "",
} as const;

export function FormControl({
    width = "select",
    hint,
    error,
    children,
}: {
    width?: keyof typeof CONTROL_WIDTHS;
    hint?: ReactNode;
    error?: ReactNode;
    children: ReactNode;
}) {
    return (
        <div className={cn("flex w-full flex-col gap-1.5", CONTROL_WIDTHS[width])}>
            {children}
            {hint && <FormHint>{hint}</FormHint>}
            <FormError text={error} />
        </div>
    );
}

export function FormRow({
    id,
    label,
    detail,
    tip,
    align = "center",
    check,
    children,
}: {
    id?: string;
    label?: string;
    detail?: ReactNode;
    tip?: ReactNode;
    align?: keyof typeof LABEL_ALIGN;
    check?: { checked: boolean; onCheckedChange: (checked: boolean) => void };
    children: ReactNode;
}) {
    const stacked = useContext(Stacked);
    const body = stacked && check && !check.checked ? null : children;
    return (
        <>
            {label === undefined ? (
                <div />
            ) : (
                <div
                    className={cn(
                        "flex min-w-0 flex-col justify-center",
                        !stacked && cn("sm:min-h-8", LABEL_ALIGN[align]),
                    )}
                >
                    <span className="flex items-center gap-1.5">
                        {check ? (
                            <CheckboxField
                                id={id}
                                label={label}
                                checked={check.checked}
                                onCheckedChange={(checked) =>
                                    check.onCheckedChange(checked === true)
                                }
                            />
                        ) : id ? (
                            <label htmlFor={id}>{label}</label>
                        ) : (
                            <span>{label}</span>
                        )}
                        {tip && <InfoTip label={`About ${label.toLowerCase()}`}>{tip}</InfoTip>}
                    </span>
                    {detail && (
                        <span className="truncate text-sm text-muted-foreground">{detail}</span>
                    )}
                </div>
            )}
            {body ? (
                <div
                    className={cn(
                        "flex min-h-8 min-w-0 flex-wrap items-center gap-2",
                        stacked ? "pb-3" : STACKED_ROW_END,
                    )}
                >
                    {body}
                </div>
            ) : (
                stacked && <div className="-mt-1" />
            )}
        </>
    );
}
