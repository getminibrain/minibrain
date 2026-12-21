import { IconShieldCheck, IconTool } from "@tabler/icons-react";
import { Badge, Button } from "obp-ui";
import {
    type DamagedFile,
    type DatasetVersionInfo,
    useRepairDatasetVersion,
    useVerifyDatasetVersion,
} from "~/api/dataQueries";
import { ErrorLine } from "~/components/Section";
import { AboutPart, Fact, Facts } from "./parts";

const DAMAGED =
    "The file no longer matches its SHA-256: it was changed, cut or replaced in storage. Repair saves it again from its sources.";
const TIP =
    "The rows are one file named by its SHA-256, checked whenever it is read. Verify file reads it whole now; Repair saves a damaged file again from the version's sources.";

function State({ broken, checked }: { broken: boolean; checked: boolean }) {
    if (broken) {
        return <Badge variant="destructive">Damaged</Badge>;
    }
    if (checked) {
        return <Badge variant="success">Intact</Badge>;
    }
    return <span className="text-muted-foreground">Checked when read</span>;
}

export function VersionIntegrity({
    datasetVersion,
    damage,
}: {
    datasetVersion: DatasetVersionInfo;
    damage: DamagedFile | null;
}) {
    const verify = useVerifyDatasetVersion(datasetVersion.id);
    const repair = useRepairDatasetVersion(datasetVersion.id);
    const found = repair.data ?? verify.data;
    const broken = found ? !found.intact : damage !== null;
    const repairable = found ? found.repairable : Boolean(damage?.repair);
    const detail = found?.detail ?? (damage ? DAMAGED : undefined);
    return (
        <AboutPart
            title="Integrity"
            tip={TIP}
            action={
                <Button
                    variant="outline"
                    size="sm"
                    loading={verify.isPending}
                    disabled={repair.isPending}
                    onClick={() => {
                        repair.reset();
                        verify.mutate();
                    }}
                >
                    <IconShieldCheck />
                    Verify file
                </Button>
            }
        >
            <Facts>
                <Fact
                    label="SHA-256"
                    value={<span className="font-mono">{datasetVersion.hash.slice(0, 16)}</span>}
                />
                <Fact label="State" value={<State broken={broken} checked={Boolean(found)} />} />
            </Facts>
            {detail && <p className={broken ? undefined : "text-muted-foreground"}>{detail}</p>}
            {broken && repairable && (
                <Button
                    className="w-fit"
                    loading={repair.isPending}
                    disabled={verify.isPending}
                    onClick={() => repair.mutate()}
                >
                    <IconTool />
                    Repair
                </Button>
            )}
            <ErrorLine error={repair.error ?? verify.error} />
        </AboutPart>
    );
}
