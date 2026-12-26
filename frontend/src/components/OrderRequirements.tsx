import type { OrderContext } from "@/lib/api";

const labels = { self: "For you", friend: "For a friend", shared: "Shared meal" };

export function OrderRequirements({ context }: { context: OrderContext }) {
  const { recipient, diet, allergens, budget, additional_preferences, unknown } = context;
  return (
    <div className="rounded-xl border border-slate-700/70 px-3 py-2 text-xs leading-5 text-slate-300">
      <p className="font-semibold text-slate-100">
        {labels[recipient]}{context.city && ` · ${context.city}`}{diet && ` · ${diet}`}{budget != null && ` · ₹${budget} ${context.max_total != null ? "limit" : "preferred budget"}`}
      </p>
      {!!allergens?.length && <p>Exclude {allergens.map(a => a.replaceAll("_", " ")).join(", ")}</p>}
      {allergens?.length === 0 && !unknown.includes("allergies") && <p>No allergies listed</p>}
      {!!unknown.length && <p className="text-amber-300">Unknown for guest · {unknown.join(", ")}</p>}
      {!!additional_preferences.length && <p className="break-words">Preferences · {additional_preferences.join(", ")}</p>}
    </div>
  );
}
