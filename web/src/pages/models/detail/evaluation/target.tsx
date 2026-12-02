import { NumberField, Switch } from "obp-ui";
import type { PromotionInfo } from "~/api/client";

const DEFAULT_TARGET = 0.85;

export function TargetEditor({
    id,
    value,
    metric,
    onChange,
}: {
    id: string;
    value: PromotionInfo;
    metric: string;
    onChange: (value: PromotionInfo) => void;
}) {
    const target = value.target ?? null;
    const requires = value.requires_target ?? true;
    return (
        <div id={id} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2">
                <label htmlFor={`${id}-on`} className="flex items-center gap-2">
                    <Switch
                        id={`${id}-on`}
                        checked={target !== null}
                        onCheckedChange={(checked) =>
                            onChange({ ...value, target: checked ? DEFAULT_TARGET : null })
                        }
                    />
                    {metric} of at least
                </label>
                <NumberField
                    aria-label="Target score in percent"
                    value={(target ?? DEFAULT_TARGET) * 100}
                    min={0}
                    max={100}
                    step={1}
                    disabled={target === null}
                    onValueChange={(next) => onChange({ ...value, target: (next ?? 0) / 100 })}
                    className="w-28"
                />
                <span className={target === null ? "text-muted-foreground" : undefined}>%</span>
            </div>
            <label
                htmlFor={`${id}-required`}
                className={
                    target === null
                        ? "flex items-center gap-2 text-muted-foreground"
                        : "flex items-center gap-2"
                }
            >
                <Switch
                    id={`${id}-required`}
                    checked={requires}
                    disabled={target === null}
                    onCheckedChange={(checked) => onChange({ ...value, requires_target: checked })}
                />
                Deploy only versions that meet it
            </label>
        </div>
    );
}
