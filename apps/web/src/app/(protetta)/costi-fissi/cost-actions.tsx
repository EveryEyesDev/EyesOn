"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import Icon from "@/components/icons";
import { send } from "@/lib/api";
import type { CostCategory, FixedCost } from "@/lib/types";
import { errorClass, inputClass, secondaryButtonClass } from "@/lib/ui";

import CostDialog from "./cost-dialog";

// "Nuovo costo" in the page header.
export function NewCost({ categories }: { categories: CostCategory[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="primary-button">
        <Icon name="piu" size={16} />
        Nuovo costo
      </button>
      {open && <CostDialog categories={categories} onClose={() => setOpen(false)} />}
    </>
  );
}

// Edit and Delete on a cost row.
export function CostRowActions({ cost, categories }: { cost: FixedCost; categories: CostCategory[] }) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    if (!window.confirm(`Eliminare "${cost.description}"? Sparisce anche dagli anni passati.`)) return;
    const result = await send("DELETE", `/api/costs/${cost.id}`);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  return (
    <div className="flex flex-wrap justify-end gap-1.5">
      <button type="button" onClick={() => setEditing(true)} className={secondaryButtonClass} aria-label={`Modifica ${cost.description}`}>
        <Icon name="matita" size={15} />
        <span className="md:sr-only">Modifica</span>
      </button>
      <button type="button" onClick={remove} className={`${secondaryButtonClass} text-bad-ink!`} aria-label={`Elimina ${cost.description}`}>
        <Icon name="cestino" size={15} />
        <span className="md:sr-only">Elimina</span>
      </button>
      {error && <p className={errorClass}>{error}</p>}
      {editing && <CostDialog categories={categories} cost={cost} onClose={() => setEditing(false)} />}
    </div>
  );
}

// Categories: they can be renamed and, if they have no costs, deleted. New ones
// are born from the cost form.
export function Categories({ categories }: { categories: CostCategory[] }) {
  const router = useRouter();
  const [editing, setEditing] = useState<number | null>(null);
  const [error, setError] = useState("");

  async function rename(id: number, name: string) {
    setError("");
    const result = await send("PATCH", `/api/costs/categories/${id}`, { name });
    if (!result.ok) return setError(result.message);
    setEditing(null);
    router.refresh();
  }

  async function remove(category: CostCategory) {
    setError("");
    if (!window.confirm(`Eliminare la categoria "${category.name}"?`)) return;
    const result = await send("DELETE", `/api/costs/categories/${category.id}`);
    if (result.ok) router.refresh();
    else setError(result.message);
  }

  if (categories.length === 0) return <p className="text-sm text-neutral-500">Le categorie si creano dal modulo del costo.</p>;
  return (
    <div className="space-y-2">
      <ul className="divide-y divide-neutral-100">
        {categories.map((category) => (
          <li key={category.id} className="flex flex-wrap items-center gap-2 py-2.5">
            {editing === category.id ? (
              <form
                className="flex min-w-0 flex-1 flex-wrap gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  rename(category.id, String(new FormData(event.currentTarget).get("name") ?? "").trim());
                }}
              >
                <input name="name" required maxLength={80} defaultValue={category.name} autoFocus aria-label="Nuovo nome" className={`${inputClass} min-w-0 flex-1 basis-40`} />
                <button type="submit" className={secondaryButtonClass}>
                  Salva
                </button>
                <button type="button" onClick={() => setEditing(null)} className={secondaryButtonClass}>
                  Annulla
                </button>
              </form>
            ) : (
              <>
                <span className="min-w-0 flex-1 truncate text-sm font-semibold">{category.name}</span>
                <span className="text-xs text-neutral-500">{category.costs === 1 ? "1 costo" : `${category.costs} costi`}</span>
                <button type="button" onClick={() => setEditing(category.id)} className="icon-button" aria-label={`Rinomina ${category.name}`}>
                  <Icon name="matita" size={15} />
                </button>
                {category.costs === 0 && (
                  <button type="button" onClick={() => remove(category)} className="icon-button text-bad-ink!" aria-label={`Elimina ${category.name}`}>
                    <Icon name="cestino" size={15} />
                  </button>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
      {error && <p className={errorClass}>{error}</p>}
    </div>
  );
}
