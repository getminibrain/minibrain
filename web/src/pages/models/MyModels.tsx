import { When } from "~/components/When";

export function Updated({ value }: { value: string }) {
    return <When value={value} className="text-muted-foreground" />;
}
