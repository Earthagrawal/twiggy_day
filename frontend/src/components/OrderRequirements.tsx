import { ShieldCheck } from "lucide-react";
import type { OrderContext } from "@/lib/api";

const labels = { self: "For you", friend: "For a friend", shared: "Shared meal" };
const diets: Record<string, string> = {
  veg: "Vegetarian", nonveg: "Non-veg", jain: "Jain", eggetarian: "Eggetarian",
};

export function OrderRequirements({ context }: { context: OrderContext }) {
  const { recipient, city, diet, allergens, budget, max_total, additional_preferences, unknown } = context;
  const limit = max_total ?? budget;
  const summary = [
    diet && (diets[diet] || diet),
    limit != null && `₹${limit.toLocaleString("en-IN")} ${max_total != null ? "limit" : "preferred budget"}`,
  ].filter(Boolean).join(" · ");

  return (
    <div className="flex gap-2.5 rounded-xl bg-twiggy-cream p-3 text-xs leading-5 text-twiggy-muted [overflow-wrap:anywhere]">
      <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-twiggy-ink" />
      <div>
        <p className="text-[13px] font-semibold text-twiggy-ink">
          {labels[recipient]}{city && ` · ${city}`}
        </p>
        {summary && <p>{summary}</p>}
        {!!allergens?.length && (
          <p className="font-medium text-twiggy-ink">Exclude {allergens.map(a => a.replaceAll("_", " ")).join(", ")}</p>
        )}
        {allergens?.length === 0 && !unknown.includes("allergies") && <p>No allergies listed</p>}
        {!!unknown.length && <p className="font-medium text-amber-800">Unknown for guest · {unknown.join(", ")}</p>}
        {!!additional_preferences.length && <p>Preferences · {additional_preferences.join(", ")}</p>}
      </div>
    </div>
  );
}
