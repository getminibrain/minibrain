import { IconChevronDown } from "@tabler/icons-react";
import {
    Popover,
    PopoverContent,
    PopoverTrigger,
    SearchList,
    Select,
    SelectContent,
    SelectGroup,
    SelectItem,
    SelectLabel,
    SelectSeparator,
    SelectTrigger,
    SelectValue,
    cn,
    selectTriggerVariants,
} from "obp-ui";
import { Fragment, type ReactNode, useState } from "react";

const SEARCH_PAST = 50;

export type PickOption = {
    value: string;
    label: ReactNode;
    meta?: ReactNode;
    icon?: ReactNode;
    description?: ReactNode;
    disabled?: boolean;
    separated?: boolean;
    group?: string;
    text?: string;
};

type Section = { group?: string; options: PickOption[] };

function sectionsOf(options: PickOption[]): Section[] {
    const sections: Section[] = [];
    for (const option of options) {
        const last = sections.at(-1);
        if (last && last.group === option.group) {
            last.options.push(option);
        } else {
            sections.push({ group: option.group, options: [option] });
        }
    }
    return sections;
}

function pickItem(option: PickOption, large: boolean | undefined) {
    return (
        <SelectItem
            key={option.value}
            value={option.value}
            disabled={option.disabled}
            icon={option.icon}
            description={option.description}
            className={
                large
                    ? "gap-3 py-2.5 pl-3 [&_[data-slot=select-item-icon]]:size-5 [&_[data-slot=select-item-icon]_svg]:size-5"
                    : undefined
            }
        >
            <span className="truncate">{option.label}</span>
            {option.meta && (
                <span
                    data-pick-meta
                    className="ml-auto truncate pl-4 text-sm text-muted-foreground tabular-nums"
                >
                    {option.meta}
                </span>
            )}
        </SelectItem>
    );
}

function words(node: ReactNode): string {
    return typeof node === "string" || typeof node === "number" ? String(node) : "";
}

function optionText(option: PickOption): string {
    return [
        option.text ?? words(option.label),
        words(option.meta),
        words(option.description),
        option.group,
    ]
        .filter(Boolean)
        .join(" ");
}

function SearchChoice({ option }: { option: PickOption }) {
    return (
        <span
            aria-disabled={option.disabled || undefined}
            className={cn(
                "flex min-w-0 flex-1 items-center gap-3",
                option.disabled && "text-muted-foreground",
            )}
        >
            {option.icon && (
                <span className="flex size-4 shrink-0 items-center justify-center text-muted-foreground">
                    {option.icon}
                </span>
            )}
            <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate">{option.label}</span>
                {(option.description || option.group) && (
                    <span className="truncate text-sm text-muted-foreground">
                        {option.description ?? option.group}
                    </span>
                )}
            </span>
            {option.meta && (
                <span className="shrink-0 truncate text-sm text-muted-foreground tabular-nums">
                    {option.meta}
                </span>
            )}
        </span>
    );
}

function SearchPick({
    id,
    ariaLabel,
    value,
    options,
    onChange,
    placeholder,
    invalid,
    disabled,
}: {
    id: string;
    ariaLabel?: string;
    value: string | null;
    options: PickOption[];
    onChange: (value: string) => void;
    placeholder?: string;
    invalid?: boolean;
    disabled?: boolean;
}) {
    const [open, setOpen] = useState(false);
    const selected = options.find((option) => option.value === value);
    const items = options.filter((option) => option.value !== value);
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <button
                    type="button"
                    id={id}
                    disabled={disabled}
                    aria-label={ariaLabel}
                    aria-invalid={invalid || undefined}
                    aria-haspopup="dialog"
                    className={cn(selectTriggerVariants(), "w-full")}
                >
                    <span className={cn("min-w-0 truncate", !selected && "text-muted-foreground")}>
                        {selected ? selected.label : placeholder}
                    </span>
                    <IconChevronDown aria-hidden="true" className="size-4 opacity-60" />
                </button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-(--anchor-width) min-w-96 p-2">
                <SearchList
                    items={items}
                    itemKey={(option) => option.value}
                    itemText={optionText}
                    renderItem={(option) => <SearchChoice option={option} />}
                    onPick={(option) => {
                        if (!option.disabled) {
                            onChange(option.value);
                            setOpen(false);
                        }
                    }}
                    label="Search choices"
                    placeholder="Search"
                    empty="Nothing matches."
                />
            </PopoverContent>
        </Popover>
    );
}

export function PickSelect({
    id,
    ariaLabel,
    value,
    options,
    onChange,
    placeholder,
    invalid,
    disabled,
    compact,
    menuClassName,
    large,
}: {
    id: string;
    ariaLabel?: string;
    value: string | null;
    options: PickOption[];
    onChange: (value: string) => void;
    placeholder?: string;
    invalid?: boolean;
    disabled?: boolean;
    compact?: boolean;
    menuClassName?: string;
    large?: boolean;
}) {
    if (options.length > SEARCH_PAST) {
        return (
            <SearchPick
                id={id}
                ariaLabel={ariaLabel}
                value={value}
                options={options}
                onChange={onChange}
                placeholder={placeholder}
                invalid={invalid}
                disabled={disabled}
            />
        );
    }
    const selected = large ? options.find((option) => option.value === value) : undefined;
    return (
        <Select
            value={value}
            disabled={disabled}
            onValueChange={(next) => next !== null && onChange(String(next))}
        >
            <SelectTrigger
                id={id}
                aria-label={ariaLabel}
                aria-invalid={invalid || undefined}
                className={cn(
                    "w-full",
                    large && "h-auto min-h-12 px-3 py-1.5",
                    compact ? "[&_[data-pick-meta]]:hidden" : "max-sm:[&_[data-pick-meta]]:hidden",
                )}
            >
                {selected ? (
                    <span className="flex min-w-0 items-center gap-2.5">
                        {selected.icon && (
                            <span className="flex size-5 shrink-0 items-center justify-center text-muted-foreground [&_svg]:size-5">
                                {selected.icon}
                            </span>
                        )}
                        <span className="flex min-w-0 flex-col text-left">
                            <span className="truncate">{selected.label}</span>
                            {selected.description && (
                                <span className="truncate text-sm text-muted-foreground">
                                    {selected.description}
                                </span>
                            )}
                        </span>
                    </span>
                ) : (
                    <SelectValue placeholder={placeholder} />
                )}
            </SelectTrigger>
            <SelectContent className={menuClassName}>
                {sectionsOf(options).map((section, index) =>
                    section.group ? (
                        <Fragment key={`group:${section.group}`}>
                            {index > 0 && <SelectSeparator />}
                            <SelectGroup>
                                <SelectLabel>{section.group}</SelectLabel>
                                {section.options.map((option) => pickItem(option, large))}
                            </SelectGroup>
                        </Fragment>
                    ) : (
                        section.options.map((option) => (
                            <Fragment key={option.value}>
                                {option.separated && <SelectSeparator />}
                                {pickItem(option, large)}
                            </Fragment>
                        ))
                    ),
                )}
            </SelectContent>
        </Select>
    );
}
