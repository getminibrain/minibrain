import { HealthPanel } from "~/components/HealthPanel";
import { PageHeader } from "~/components/PageHeader";
import { Page, PanelColumns, PanelSections } from "~/components/Section";
import { GetStarted } from "./home/GetStarted";
import { JobsPanel } from "./home/JobsPanel";
import { JourneyStrip } from "./home/JourneyStrip";
import { ModelsPanel } from "./home/ModelsPanel";
import { useHomeData } from "./home/data";

export function HomePage() {
    const data = useHomeData();
    return (
        <Page wide>
            <PageHeader title="Home" />
            <PanelSections>
                <GetStarted data={data} />
                <JourneyStrip data={data} />
                <ModelsPanel data={data} />
                <PanelColumns stretch>
                    <HealthPanel />
                    <JobsPanel data={data} />
                </PanelColumns>
            </PanelSections>
        </Page>
    );
}
