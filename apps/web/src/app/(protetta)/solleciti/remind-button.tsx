"use client";

import { useState } from "react";

import type { DunningTemplate, OverdueItem } from "@/lib/types";

import SendDialog from "./send-dialog";

// A row's "Sollecita" button: opens the reminder dialog.
export default function RemindButton({ item, templates, configured }: { item: OverdueItem; templates: DunningTemplate[]; configured: boolean }) {
  const [open, setOpen] = useState(false);
  if (templates.length === 0) return null;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="secondary-button">
        {item.sent_count > 0 ? "Sollecita di nuovo" : "Sollecita"}
      </button>
      {open && <SendDialog item={item} templates={templates} configured={configured} onClose={() => setOpen(false)} />}
    </>
  );
}
