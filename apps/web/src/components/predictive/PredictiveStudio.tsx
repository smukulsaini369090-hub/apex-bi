"use client";

import { AlertTriangle, SlidersHorizontal, TrendingUp } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { AnomalyPanel } from "./AnomalyPanel";
import { ForecastPanel } from "./ForecastPanel";
import { SimulatorPanel } from "./SimulatorPanel";

export function PredictiveStudio() {
  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-1">
        <h1 className="text-xl font-semibold tracking-tight text-ink">
          Predict &amp; What-If
        </h1>
        <p className="text-xs text-ink-secondary">
          Project future trends, spot unusual spikes or drops, and test business scenarios before
          you commit — all calculated deterministically from your dataset.
        </p>
      </section>

      <Tabs defaultValue="forecast" className="flex flex-col gap-4">
        <TabsList className="w-fit bg-raised">
          <TabsTrigger value="forecast" className="gap-1.5 text-xs">
            <TrendingUp className="size-3.5" aria-hidden="true" />
            <span>Forecast</span>
          </TabsTrigger>
          <TabsTrigger value="anomalies" className="gap-1.5 text-xs">
            <AlertTriangle className="size-3.5" aria-hidden="true" />
            <span>Anomaly Alerts</span>
          </TabsTrigger>
          <TabsTrigger value="simulator" className="gap-1.5 text-xs">
            <SlidersHorizontal className="size-3.5" aria-hidden="true" />
            <span>What-If Simulator</span>
          </TabsTrigger>
        </TabsList>

        <TabsContent value="forecast" className="mt-0">
          <ForecastPanel />
        </TabsContent>
        <TabsContent value="anomalies" className="mt-0">
          <AnomalyPanel />
        </TabsContent>
        <TabsContent value="simulator" className="mt-0">
          <SimulatorPanel />
        </TabsContent>
      </Tabs>
    </div>
  );
}
