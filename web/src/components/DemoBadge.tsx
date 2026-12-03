import { Badge } from "obp-ui";

export const DEMO_TAG = "minibrain:demo";

export function DemoBadge({ demo = true }: { demo?: boolean }) {
    return demo ? (
        <Badge variant="neutral" className="shrink-0">
            Demo
        </Badge>
    ) : null;
}
