import { IconTrash } from "@tabler/icons-react";
import { DropdownMenuItem, DropdownMenuSeparator } from "obp-ui";
import { useId } from "react";

export function DeleteMenuItem({
    label = "Delete",
    blocked = null,
    onSelect,
}: {
    label?: string;
    blocked?: string | null;
    onSelect: () => void;
}) {
    const reason = useId();
    return (
        <>
            <DropdownMenuSeparator />
            <DropdownMenuItem
                variant="destructive"
                disabled={blocked !== null}
                aria-describedby={blocked ? reason : undefined}
                onSelect={onSelect}
            >
                <IconTrash />
                {label}
            </DropdownMenuItem>
            {blocked && (
                <p
                    id={reason}
                    className="pr-2.5 pb-1.5 pl-9 text-sm whitespace-normal text-muted-foreground"
                >
                    {blocked}
                </p>
            )}
        </>
    );
}
