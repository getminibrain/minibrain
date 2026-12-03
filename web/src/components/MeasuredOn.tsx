import type { components } from "~/api/schema";
import { PoolLink } from "~/components/PoolLink";

type Measured = Pick<
    components["schemas"]["EvalCost"],
    "device_name" | "pool" | "requests" | "batch_size"
>;

export function MeasuredOn({ cost }: { cost: Measured }) {
    const rows = cost.requests.toLocaleString();
    return (
        <>
            {`Measured on ${cost.device_name}`}
            {cost.pool && (
                <>
                    {" (pool "}
                    <PoolLink name={cost.pool} />
                    {")"}
                </>
            )}
            {`: ${rows} held-out requests in batches of ${cost.batch_size ?? 1}.`}
        </>
    );
}
