import { Link } from "obp-ui";
import type { VersionInfo } from "~/api/client";
import { useModel } from "~/api/queries";
import { ChangeNotice } from "./DatasetVersions";
import { datasetCompareHref } from "./catalogue";

export function datasetVersionDiffHref(before: VersionInfo, after: VersionInfo): string | null {
    const dataset = after.dataset_slug;
    const from = before.dataset_version_number;
    const to = after.dataset_version_number;
    if (!dataset || before.dataset_slug !== dataset || !from || !to || from === to) {
        return null;
    }
    return datasetCompareHref(dataset, from, to);
}

export function ModelDataNotice({ slug }: { slug: string }) {
    const detail = useModel(slug);
    return (
        <ChangeNotice
            changed={detail.data?.changed}
            datasetVersion={detail.data?.dataset_version}
            dataset={detail.data?.dataset}
            after="New versions train on it until the dataset is updated."
        />
    );
}

export function DataVersus({
    versions,
    number,
    against,
}: {
    versions: VersionInfo[] | undefined;
    number: number;
    against: number | undefined;
}) {
    const version = versions?.find((item) => item.number === number);
    const other = versions?.find((item) => item.number === against);
    if (!version || !other || other.number === version.number) {
        return <span className="text-muted-foreground">–</span>;
    }
    if (other.dataset_version_id === version.dataset_version_id) {
        return <span className="font-normal text-muted-foreground">Same data</span>;
    }
    const [before, after] = other.number < version.number ? [other, version] : [version, other];
    const href = datasetVersionDiffHref(before, after);
    return href ? (
        <Link href={href} className="font-normal text-primary hover:underline">
            Compare data
        </Link>
    ) : (
        <span className="font-normal text-muted-foreground">Other data</span>
    );
}
