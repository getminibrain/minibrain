import { useEffect } from "react";
import type { SqlDatabaseChoice, SqlDatabaseOption } from "~/api/client";
import { useSqlDatabases } from "~/api/queries";
import { PickSelect } from "~/components/PickSelect";
import { ErrorLine } from "~/components/Section";

const CONNECTION = "connection:";
const DEMO = "demo:";

export function databaseKey(item: { connection_id?: number | null; demo?: string | null }):
    | string
    | null {
    if (item.connection_id !== null && item.connection_id !== undefined) {
        return `${CONNECTION}${item.connection_id}`;
    }
    return item.demo ? `${DEMO}${item.demo}` : null;
}

export function databaseChoice(key: string | null): SqlDatabaseChoice | undefined {
    if (key?.startsWith(CONNECTION)) {
        return { connection_id: Number(key.slice(CONNECTION.length)) };
    }
    if (key?.startsWith(DEMO)) {
        return { demo: key.slice(DEMO.length) };
    }
    return undefined;
}

export const DATABASE_PROBLEM = "Pick the database its queries run on.";

function optionOf(item: SqlDatabaseOption) {
    return {
        value: databaseKey(item) ?? item.name,
        label: item.name,
        meta: item.dialect,
        description: item.description,
    };
}

export function DatabasePicker({
    id,
    value,
    invalid,
    onChange,
}: {
    id: string;
    value: string | null;
    invalid?: boolean;
    onChange: (key: string) => void;
}) {
    const databases = useSqlDatabases(true);
    const options = (databases.data ?? []).map(optionOf);
    const only = options.length === 1 ? options[0].value : null;
    useEffect(() => {
        if (value === null && only !== null) {
            onChange(only);
        }
    }, [value, only, onChange]);
    return (
        <div className="flex w-full flex-col gap-2 sm:max-w-sm">
            <PickSelect
                id={id}
                value={value}
                placeholder={databases.isLoading ? "Loading databases…" : "Pick a database"}
                invalid={invalid}
                options={options}
                onChange={onChange}
            />
            {databases.isSuccess && options.length === 0 && (
                <p className="text-sm text-muted-foreground">
                    No database yet: an admin adds a PostgreSQL or MySQL connection in Settings,
                    Connections.
                </p>
            )}
            <ErrorLine error={databases.error} onRetry={databases.refetch} />
        </div>
    );
}
