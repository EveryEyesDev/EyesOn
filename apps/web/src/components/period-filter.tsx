"use client";

// The period picker, with the controls of the design prototype (ADR-0023):
// "Periodo Quest'anno ▾", the two dates and "Confronto ▾", in the page header.
// A preset period applies right away; changing a date turns the period into
// "Date scelte" and it applies with the button. On the phone the controls sit
// one below the other, all as wide as the box and with the arrow aligned right
// (before, they wrapped with different widths). Side-by-side dates do not fit:
// the year got cut.
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { COMPARE_LABELS, PRESETS, type Period, type Preset } from "@/lib/period";
import type { Compare } from "@/lib/types";

import Dropdown from "./dropdown";

export default function PeriodFilter({
  period,
  shown,
  extra = {},
}: {
  period: Period;
  shown: { start: string; end: string };
  // Other page parameters to keep (e.g. the view in Margin).
  extra?: Record<string, string>;
}) {
  const router = useRouter();
  const [preset, setPreset] = useState<Preset>(period.preset);

  function go(values: { periodo: string; dal?: string; al?: string; confronto: string }) {
    const query = new URLSearchParams(extra);
    query.set("periodo", values.periodo);
    if (values.periodo === "date" && values.dal && values.al) {
      query.set("dal", values.dal);
      query.set("al", values.al);
    }
    query.set("confronto", values.confronto);
    router.push(`?${query.toString()}`);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    go({
      periodo: String(form.get("periodo")),
      dal: String(form.get("dal") ?? ""),
      al: String(form.get("al") ?? ""),
      confronto: String(form.get("confronto")),
    });
  }

  return (
    <form
      onSubmit={submit}
      className="grid w-full gap-2 md:flex md:w-auto md:flex-wrap md:items-center max-md:[&_.select-control]:w-full max-md:[&_.select-control>svg]:ml-auto"
    >
      <div>
        <Dropdown
          label="Periodo"
          name="periodo"
          value={preset}
          options={PRESETS.map((p) => ({ value: p.value, label: p.value === "date" ? "Date scelte" : p.label }))}
          onChange={(value) => {
            setPreset(value as Preset);
            if (value !== "date") go({ periodo: value, confronto: period.compare });
          }}
          ariaLabel="Periodo"
        />
      </div>
      <label className="select-control min-w-0">
        <span className="text-neutral-400">Dal</span>
        <input type="date" name="dal" defaultValue={shown.start} onChange={() => setPreset("date")} className="min-w-0 flex-1 bg-transparent font-semibold" />
      </label>
      <label className="select-control min-w-0">
        <span className="text-neutral-400">Al</span>
        <input type="date" name="al" defaultValue={shown.end} onChange={() => setPreset("date")} className="min-w-0 flex-1 bg-transparent font-semibold" />
      </label>
      <div>
        <Dropdown
          label="Confronto"
          name="confronto"
          value={period.compare}
          options={(Object.keys(COMPARE_LABELS) as Compare[]).map((value) => ({ value, label: COMPARE_LABELS[value] }))}
          onChange={(value) => go({ periodo: preset, dal: shown.start, al: shown.end, confronto: value })}
          ariaLabel="Confronto"
          alignRight
        />
      </div>
      {preset === "date" && (
        <button type="submit" className="primary-button">
          Applica le date
        </button>
      )}
    </form>
  );
}
