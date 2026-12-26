import { useState } from "react";
import { MapPin } from "lucide-react";
import type { CheckoutApproval } from "@/lib/api";
import { OrderRequirements } from "./OrderRequirements";

type Props = {
  approval: CheckoutApproval;
  disabled: boolean;
  onReply: (text: string) => void;
  onEdit: () => void;
  editing: boolean;
  onEditingChange: (editing: boolean) => void;
  onAddress: (address: string) => void;
};

export function CheckoutCard({ approval, disabled, onReply, onEdit, editing, onEditingChange, onAddress }: Props) {
  const { preview, second_step } = approval;
  const [address, setAddress] = useState(preview.delivery_address);
  const amount = preview.total_amount.toLocaleString("en-US");
  const quantity = preview.items.reduce((sum, item) => sum + item.quantity, 0);
  const action = preview.repeat_of ? "Yes, repeat order" : !second_step && preview.requires_high_value_confirmation
    ? "Confirm address & review total" : "Confirm address & place order";

  return (
    <section aria-label="Order preview" className="rounded-2xl border border-[#363d49] bg-[#151922] p-4 text-sm text-slate-100">
      {second_step && (
        <div role="alert" className="mb-3 rounded-xl border border-amber-400/50 bg-amber-950/40 p-3 text-amber-200">
          <p className="font-semibold">High-value order</p>
          <p>Place this order for {quantity} {quantity === 1 ? "item" : "items"} at ₹{amount}?</p>
        </div>
      )}
      <h3 className="font-semibold">{preview.restaurant.name}</h3>
      <OrderRequirements context={preview.order_context} />
      <div className="my-3 rounded-xl bg-[#0f131b] p-3">
        <div className="mb-1 flex items-center gap-2 text-xs font-medium text-slate-300">
          <MapPin className="h-4 w-4 text-[#FC8019]" aria-hidden="true" />
          Deliver to · {preview.eta_minutes} min
          {!preview.repeat_of && !editing && <button type="button" disabled={disabled} className="ml-auto text-[#FC8019]"
            onClick={() => onEditingChange(true)}>Change</button>}
        </div>
        {editing ? (
          <form onSubmit={(event) => {
            event.preventDefault();
            if (!disabled && address.trim()) onAddress(address.trim());
          }}>
            <label className="block text-xs text-slate-300">
              {preview.order_context.recipient === "friend" ? "Friend’s address" : "Address for this order"} in {preview.order_context.city}
              <input autoFocus required maxLength={255} disabled={disabled} value={address}
                onChange={(e) => setAddress(e.target.value)} placeholder="Flat, street, locality"
                className="my-2 block w-full rounded-lg border border-slate-600 bg-[#151922] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none" />
            </label>
            <p className="mb-2 text-xs text-slate-400">Only for this order. Review the updated bill before placing it.</p>
            <div className="flex flex-wrap items-center gap-3">
              <button disabled={disabled || !address.trim()} className="rounded-lg bg-[#FC8019] px-3 py-2 font-semibold text-black disabled:opacity-50">
                Update preview
              </button>
              {!preview.requires_delivery_address && <button type="button" disabled={disabled}
                onClick={() => { setAddress(preview.delivery_address); onEditingChange(false); }}>Keep current address</button>}
            </div>
          </form>
        ) : <p className="break-words font-medium">{preview.delivery_address}</p>}
      </div>
      {preview.notes && <p className="mt-1 break-words text-xs">{preview.notes}</p>}
      <div className="my-3 space-y-2 border-y border-[#363d49] py-3 tabular-nums">
        {preview.items.map((item) => (
          <div key={item.dish_id} className="flex justify-between gap-3">
            <span>{item.name} × {item.quantity}</span><span>₹{item.line_total}</span>
          </div>
        ))}
        <p className="flex justify-between font-semibold">Total <span>₹{preview.total_amount}</span></p>
      </div>
      {preview.warnings.map((w) =>
        <p key={w} className="mb-2 text-xs text-amber-300">{w}</p>)}
      <div className="flex flex-wrap gap-2">
        {!editing && <button type="button" disabled={disabled} onClick={() => onReply(preview.repeat_of ? "Okay" : second_step ? `Confirm ₹${amount}` : "Yes")}
          className="rounded-xl bg-[#FC8019] px-3 py-2 font-semibold text-black disabled:opacity-50">
          {action} · ₹{amount}
        </button>}
        {!preview.repeat_of && !editing && <button type="button" disabled={disabled} className="rounded-xl border border-slate-600 px-3 py-2" onClick={onEdit}>Edit in chat</button>}
        <button type="button" disabled={disabled} className="px-2 py-2 text-slate-300" onClick={() => onReply("No")}>{preview.repeat_of ? "No, keep original" : "Cancel"}</button>
      </div>
    </section>
  );
}
