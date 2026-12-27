import { useState } from "react";
import { AlertTriangle, Clock, MapPin, ReceiptText } from "lucide-react";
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

const primaryButton = "min-h-11 rounded-xl bg-twiggy-orange px-3 py-2.5 font-semibold text-white disabled:opacity-50 [@media(hover:hover)_and_(pointer:fine)]:enabled:hover:bg-[#c83c18]";
const secondaryButton = "min-h-11 rounded-lg px-3 text-[13px] font-semibold text-twiggy-muted disabled:opacity-50 [@media(hover:hover)_and_(pointer:fine)]:enabled:hover:bg-twiggy-cream";

export function CheckoutCard({ approval, disabled, onReply, onEdit, editing, onEditingChange, onAddress }: Props) {
  const { preview, second_step } = approval;
  const [address, setAddress] = useState(preview.delivery_address);
  const amount = preview.total_amount.toLocaleString("en-US");
  const quantity = preview.items.reduce((sum, item) => sum + item.quantity, 0);
  const action = preview.repeat_of ? "Yes, repeat order" : !second_step && preview.requires_high_value_confirmation
    ? "Confirm address & review total" : "Confirm address & place order";

  return (
    <section
      aria-label="Order preview"
      className="w-full max-w-lg rounded-2xl border border-twiggy-line bg-white px-3.5 pt-4 text-sm text-twiggy-ink shadow-sm [overflow-wrap:anywhere] sm:px-5 sm:pt-5"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs font-semibold text-twiggy-muted">
        <span className="inline-flex items-center gap-1.5">
          <ReceiptText aria-hidden="true" className="h-4 w-4 text-twiggy-orange" />
          {preview.repeat_of ? "Repeat order" : "Order preview"}
        </span>
        <span className="inline-flex items-center gap-1">
          <Clock aria-hidden="true" className="h-3.5 w-3.5" />
          {preview.eta_minutes} min
        </span>
      </div>
      <h3 className="mb-3 text-lg font-bold leading-snug tracking-tight">{preview.restaurant.name}</h3>
      <OrderRequirements context={preview.order_context} />
      <div className="my-3">
        <div className="flex items-center gap-1.5 text-[13px] font-semibold">
          <MapPin className="h-4 w-4 text-twiggy-orange" aria-hidden="true" />
          Deliver to
          {!preview.repeat_of && !editing && (
            <button
              type="button"
              disabled={disabled}
              className="-my-2 ml-auto min-h-11 rounded-lg px-1 text-[#b63814] underline-offset-4 disabled:opacity-50 hover:underline"
              onClick={() => onEditingChange(true)}
            >
              Change
            </button>
          )}
        </div>
        {editing ? (
          <form
            className="mt-2"
            onSubmit={(event) => {
              event.preventDefault();
              if (!disabled && address.trim()) onAddress(address.trim());
            }}
          >
            <label className="block text-[13px]">
              {preview.order_context.recipient === "friend" ? "Friend’s address" : "Address for this order"}
              {preview.order_context.city && ` in ${preview.order_context.city}`}
              <input
                autoFocus
                required
                maxLength={255}
                disabled={disabled}
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Flat, street, locality"
                className="my-1.5 block min-h-11 w-full rounded-xl border border-twiggy-line bg-white px-3 py-2 text-base placeholder:text-twiggy-muted focus:border-twiggy-orange focus:outline-none focus:ring-2 focus:ring-twiggy-peach"
              />
            </label>
            <p className="mb-3 text-xs leading-relaxed text-twiggy-muted">Only for this order. Review the updated bill before placing it.</p>
            <div className="flex flex-wrap items-center gap-x-1">
              <button type="submit" disabled={disabled || !address.trim()} className={primaryButton}>
                Update preview
              </button>
              {!preview.requires_delivery_address && (
                <button
                  type="button"
                  disabled={disabled}
                  className={secondaryButton}
                  onClick={() => { setAddress(preview.delivery_address); onEditingChange(false); }}
                >
                  Keep current address
                </button>
              )}
            </div>
          </form>
        ) : <p className="mt-0.5 text-[13px]">{preview.delivery_address}</p>}
        {preview.notes && <p className="mt-2 text-[13px] text-twiggy-muted">Notes · {preview.notes}</p>}
      </div>
      <ul className="space-y-2 border-y border-dashed border-twiggy-line py-3 tabular-nums">
        {preview.items.map((item) => (
          <li key={item.dish_id} className="flex items-baseline gap-2">
            <span className="shrink-0 text-twiggy-muted">{item.quantity} ×</span>
            <span className="flex-1">{item.name}</span>
            <span className="shrink-0 font-medium">₹{item.line_total.toLocaleString("en-US")}</span>
          </li>
        ))}
      </ul>
      <p className="flex justify-between py-3 text-base font-bold tabular-nums">Total <span>₹{amount}</span></p>
      {(second_step || preview.warnings.length > 0) && (
        <div role="alert" className="mb-3 flex gap-2 rounded-xl bg-amber-50 p-3 text-[13px] leading-5 text-amber-950">
          <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div className="space-y-1">
            {second_step && (
              <p className="font-semibold">
                High-value order · Place this order for {quantity} {quantity === 1 ? "item" : "items"} at ₹{amount}?
              </p>
            )}
            {preview.warnings.map((warning) => <p key={warning}>{warning}</p>)}
          </div>
        </div>
      )}
      {!editing && (
        <button
          type="button"
          disabled={disabled}
          onClick={() => onReply(preview.repeat_of ? "Okay" : second_step ? `Confirm ₹${amount}` : "Yes")}
          className={`${primaryButton} w-full text-balance`}
        >
          {action} <span className="whitespace-nowrap">· ₹{amount}</span>
        </button>
      )}
      <div className="flex flex-wrap justify-center gap-x-2 py-1">
        {!preview.repeat_of && !editing && (
          <button type="button" disabled={disabled} className={secondaryButton} onClick={onEdit}>Edit in chat</button>
        )}
        <button type="button" disabled={disabled} className={secondaryButton} onClick={() => onReply("No")}>
          {preview.repeat_of ? "No, keep original" : "Cancel"}
        </button>
      </div>
    </section>
  );
}
