import { Checkbox, Label } from "obp-ui";
import { Fragment, type ReactNode } from "react";

export type Stopping = { name: string; api: string };

export function uniqueStopping(items: Stopping[]): Stopping[] {
    return [...new Map(items.map((item) => [item.api, item])).values()];
}

function separator(index: number, count: number): string {
    if (index === 0) {
        return "";
    }
    return index === count - 1 ? " and " : ", ";
}

function named(stopping: Stopping[]): ReactNode {
    return stopping.map((item, index) => (
        <Fragment key={item.api}>
            {separator(index, stopping.length)}
            {item.name} (<span className="font-mono">{item.api}</span>)
        </Fragment>
    ));
}

export function UndeployChoice({
    stopping,
    checked,
    onCheckedChange,
}: {
    stopping: Stopping[];
    checked: boolean;
    onCheckedChange: (checked: boolean) => void;
}) {
    const one = stopping.length === 1;
    return (
        <Label className="flex items-start gap-2 font-normal">
            <Checkbox
                checked={checked}
                onCheckedChange={(value) => onCheckedChange(value === true)}
                className="mt-0.5"
            />
            <span className="flex flex-col gap-0.5">
                <span className="font-medium">
                    {one
                        ? `Undeploy ${stopping[0].name} first`
                        : `Undeploy ${stopping.length} live models first`}
                </span>
                <span className="text-sm text-muted-foreground">
                    {named(stopping)}
                    {one
                        ? " stops answering; apps calling it get errors from then on."
                        : " stop answering; apps calling them get errors from then on."}
                </span>
            </span>
        </Label>
    );
}
