import { InfoTip } from "obp-ui";
import { ConfigText } from "~/components/ConfigText";

export function PolicyLabel({ policy }: { policy: { label: string; detail?: string } }) {
    if (!policy.detail) {
        return <>{policy.label}</>;
    }
    return (
        <span className="inline-flex items-center gap-1.5">
            {policy.label}
            <InfoTip label={`About ${policy.label.toLowerCase()}`} className="relative z-20">
                <ConfigText text={policy.detail} />
            </InfoTip>
        </span>
    );
}
