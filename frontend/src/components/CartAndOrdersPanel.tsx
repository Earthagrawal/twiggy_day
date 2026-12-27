"use client";

import {
  AlertTriangle,
  ArrowRight,
  Check,
  Clock,
  Flame,
  Minus,
  Package,
  Plus,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import type { CartItem, CartSnapshot, OrderSnapshot } from "@/lib/api";
import { OrderRequirements } from "./OrderRequirements";

const STAGE_LABELS: Record<string, string> = {
  PLACED: "Order placed",
  ACCEPTED: "Restaurant accepted",
  PREPARING: "Preparing food",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
};

const price = (value: number) => "₹" + value.toLocaleString("en-IN");

interface Props {
  cart: CartSnapshot | null;
  activeOrder: OrderSnapshot | null;
  orders: OrderSnapshot[];
  cancelling: boolean;
  onChangeQty: (dishId: string, newQty: number) => void;
  onCancelOrder: (orderId: string) => void;
  onQuickPrompt: (text: string) => void;
}

function CartLine({ item, conflict, onChangeQty }: Pick<Props, "onChangeQty"> & {
  item: CartItem;
  conflict: boolean;
}) {
  const remove = item.quantity === 1;
  const stepperButton = "grid size-11 shrink-0 place-items-center rounded-lg transition-colors enabled:hover:bg-twiggy-peach disabled:opacity-40";
  return (
    <li className="space-y-2 py-3">
      <div className="flex items-baseline justify-between gap-3 font-medium">
        <span>{item.name}</span>
        <span className="shrink-0">{price(item.line_total)}</span>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1">
        <div className="space-y-1 text-xs text-twiggy-muted">
          <p>{price(item.unit_price)} each</p>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className={item.veg_type === "veg" ? "text-emerald-800" : item.veg_type === "egg" ? "text-amber-800" : "text-rose-800"}>
              {item.veg_type === "veg" ? "Veg" : item.veg_type === "egg" ? "Egg" : "Non-veg"}
            </span>
            {item.jain_friendly && <span>Jain</span>}
            {item.spice_level >= 3 && (
              <span className="inline-flex items-center gap-0.5 text-orange-800">
                <Flame className="size-3.5" aria-label="Spice level" /> {item.spice_level}/5
              </span>
            )}
          </div>
        </div>
        <div role="group" aria-label={`Quantity of ${item.name}`}
          className="ml-auto flex items-center rounded-xl border border-twiggy-line">
          <button type="button" className={stepperButton}
            onClick={() => onChangeQty(item.dish_id, item.quantity - 1)}
            disabled={conflict && !remove}
            aria-label={remove ? `Remove ${item.name}` : `Decrease quantity of ${item.name}`}>
            {remove ? <Trash2 className="size-4 text-rose-700" /> : <Minus className="size-4" />}
          </button>
          <span className="min-w-5 text-center font-semibold" aria-live="polite">{item.quantity}</span>
          <button type="button" className={stepperButton}
            onClick={() => onChangeQty(item.dish_id, item.quantity + 1)}
            disabled={conflict}
            aria-label={`Increase quantity of ${item.name}`}>
            <Plus className="size-4" />
          </button>
        </div>
      </div>
    </li>
  );
}

function OrderTracker({ order, cancelling, onCancelOrder }: Pick<Props, "cancelling" | "onCancelOrder"> & {
  order: OrderSnapshot;
}) {
  const stageIdx = order.stages.indexOf(order.status);
  const cancelled = order.status === "CANCELLED";
  const delivered = order.status === "DELIVERED";

  return (
    <section className="space-y-3">
      <h3 className="flex items-center gap-2 text-base font-semibold tracking-tight">
        <Package className="size-5 text-twiggy-orange" aria-hidden="true" />
        Live Order Tracker
      </h3>
      <div className="rounded-2xl border border-twiggy-line p-4">
        <p className="text-xs text-twiggy-muted">{order.order_id}</p>
        <p className="mt-1 font-semibold">{order.restaurant_name}</p>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <span role="status" className={`rounded-md px-2 py-1 text-[11px] font-semibold tracking-wide ${
            cancelled ? "bg-rose-50 text-rose-800" : delivered ? "bg-emerald-50 text-emerald-800" : "bg-twiggy-peach text-orange-900"
          }`}>
            {order.status}
          </span>
          <span className="font-semibold">{price(order.total_amount)}</span>
        </div>
        {!cancelled && (
          <ol className="mt-4">
            {order.stages.map((stage, index) => {
              const complete = index < stageIdx || delivered;
              const current = index === stageIdx;
              return (
                <li key={stage} aria-current={current ? "step" : undefined}
                  className="relative flex items-start gap-2.5 pb-3 text-[13px] last:pb-0">
                  {index < order.stages.length - 1 && (
                    <span className={`absolute bottom-0 left-2.5 top-5 w-px ${complete ? "bg-emerald-600" : "bg-twiggy-line"}`} />
                  )}
                  <span className={`grid size-5 shrink-0 place-items-center rounded-full ${
                    complete ? "bg-emerald-700 text-white" : current ? "bg-twiggy-peach" : "bg-twiggy-cream"
                  }`}>
                    {complete ? <Check className="size-3.5" /> :
                      <span className={`size-2 rounded-full ${current ? "bg-twiggy-orange" : "bg-stone-300"}`} />}
                  </span>
                  <span className={current ? "font-semibold" : "text-twiggy-muted"}>{STAGE_LABELS[stage] || stage}</span>
                </li>
              );
            })}
          </ol>
        )}
        {!cancelled && !delivered && (
          <div className="mt-4 space-y-1.5 border-t border-twiggy-line pt-3">
            {order.remaining_eta_minutes > 0 && (
              <p className="flex items-center gap-1.5 text-[13px] font-medium">
                <Clock className="size-4" aria-hidden="true" /> About {order.remaining_eta_minutes} min left
              </p>
            )}
            <p className="text-xs leading-5 text-twiggy-muted">Simulated updates run faster than the delivery estimate.</p>
          </div>
        )}
        {(order.status === "PLACED" || order.status === "ACCEPTED") && (
          <button type="button" disabled={cancelling}
            onClick={() => onCancelOrder(order.order_id)}
            className="mt-3 min-h-11 w-full rounded-xl border border-rose-200 text-sm font-semibold text-rose-700 transition-colors enabled:hover:bg-rose-50 disabled:opacity-60">
            {cancelling ? "Cancelling…" : "Cancel Order"}
          </button>
        )}
      </div>
    </section>
  );
}

export function CartAndOrdersPanel({
  cart,
  activeOrder,
  orders,
  cancelling,
  onChangeQty,
  onCancelOrder,
  onQuickPrompt,
}: Props) {
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  const recent = orders.slice(0, 4);
  const conflicts = cart?.conflicts ?? [];
  const tracker = activeOrder && (
    <OrderTracker order={activeOrder} cancelling={cancelling} onCancelOrder={onCancelOrder} />
  );

  return (
    <aside aria-label="Cart and orders"
      className="flex h-full min-w-0 flex-col bg-white text-sm text-twiggy-ink tabular-nums [overflow-wrap:anywhere] lg:border-l lg:border-twiggy-line">
      <div className="flex items-center justify-between gap-2 border-b border-twiggy-line px-5 py-4">
        <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <ShoppingBag className="size-5 text-twiggy-orange" aria-hidden="true" />
          Live Cart
        </h2>
        {count > 0 && <span className="text-[13px] text-twiggy-muted">{count} {count === 1 ? "item" : "items"}</span>}
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom,0px))]">
        {cart?.is_empty && tracker}
        {cart?.order_context && <OrderRequirements context={cart.order_context} />}
        {!cart ? (
          <p className="text-sm text-twiggy-muted">Waiting for your cart…</p>
        ) : cart.is_empty ? (
          <div className={activeOrder ? "py-6 text-center" : "py-[clamp(2rem,12dvh,8rem)] text-center"}>
            {!activeOrder && (
              <img src="/empty-bag.svg" width="124" height="108" alt="" className="mx-auto mb-4" />
            )}
            <p className="text-lg font-semibold tracking-tight">Your cart is empty</p>
            <p className="mx-auto mt-1.5 max-w-56 text-sm leading-5 text-twiggy-muted">
              Dishes you add in chat will appear here for review.
            </p>
          </div>
        ) : (
          <>
            {conflicts.length > 0 && (
              <div role="alert" className="rounded-xl bg-rose-50 px-3 pt-3 text-[13px] text-rose-900">
                <p className="font-semibold">Remove or replace before checkout</p>
                {conflicts.map(c => (
                  <div key={c.dish_id} className="mt-2">
                    <p>{c.reasons.join(" ")}</p>
                    <button type="button" onClick={() => onChangeQty(c.dish_id, 0)}
                      className="min-h-11 text-left font-semibold underline underline-offset-4 disabled:opacity-50">
                      Remove {c.name}
                    </button>
                  </div>
                ))}
              </div>
            )}
            <section aria-label="Cart items">
              {cart.restaurant && (
                <div className="border-b border-twiggy-line pb-3">
                  <h3 className="text-base font-semibold tracking-tight">{cart.restaurant.name}</h3>
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-twiggy-muted">
                    <span>{cart.restaurant.cuisine}</span>
                    <span className="inline-flex items-center gap-1 text-emerald-800">
                      <Clock className="size-3.5" aria-hidden="true" /> {cart.eta_minutes} min ETA
                    </span>
                  </div>
                </div>
              )}
              <ul className="divide-y divide-twiggy-line">
                {cart.items.map(item => (
                  <CartLine key={item.dish_id} item={item}
                    conflict={conflicts.some(c => c.dish_id === item.dish_id)}
                    onChangeQty={onChangeQty} />
                ))}
              </ul>
              <p className="flex justify-between gap-2 border-t border-twiggy-line pt-3 text-base font-semibold">
                Total <span aria-live="polite">{price(cart.total_amount)}</span>
              </p>
            </section>
            {(cart.requires_high_value_confirmation || cart.exceeds_user_budget) && (
              <div className="flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-[13px] text-amber-900">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <div>
                  {cart.requires_high_value_confirmation && <p>Orders over ₹2,000 need a second confirmation.</p>}
                  {cart.exceeds_user_budget && cart.user_budget != null && <p>Your total exceeds the {price(cart.user_budget)} budget.</p>}
                </div>
              </div>
            )}
            <div className="space-y-2">
              {cart.requires_delivery_address && !conflicts.length && (
                <p className="text-[13px] text-twiggy-muted">
                  Enter a delivery address{cart.order_context.city && ` in ${cart.order_context.city}`} when you preview your order.
                </p>
              )}
              <button type="button"
                onClick={() => onQuickPrompt("Preview my order so I can confirm it")}
                className="flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-twiggy-orange px-3 font-semibold text-white transition-colors enabled:hover:bg-orange-700 disabled:opacity-50">
                Preview order <ArrowRight className="size-4" aria-hidden="true" />
              </button>
              <p className="text-center text-xs text-twiggy-muted">Review in chat before confirming.</p>
            </div>
            {tracker}
          </>
        )}

        {recent.length > 0 && (
          <section className="border-t border-twiggy-line pt-4">
            <h3 className="font-semibold">Past Orders</h3>
            <ul className="divide-y divide-twiggy-line">
              {recent.map(o => (
                <li key={o.order_id} className="space-y-1 py-3">
                  <div className="flex justify-between gap-2 font-medium">
                    <span>{o.restaurant_name}</span>
                    <span className="shrink-0">{price(o.total_amount)}</span>
                  </div>
                  <div className="flex flex-wrap justify-between gap-x-2 text-xs text-twiggy-muted">
                    <span>{o.order_id}</span>
                    <span>{o.status}</span>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </aside>
  );
}
