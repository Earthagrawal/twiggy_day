"use client";

import {
  AlertTriangle,
  Clock,
  Flame,
  Minus,
  Package,
  Plus,
  ShoppingBag,
  Trash2,
  XCircle,
} from "lucide-react";
import type { CartSnapshot, OrderSnapshot } from "@/lib/api";
import { OrderRequirements } from "./OrderRequirements";

const STAGE_LABELS: Record<string, string> = {
  PLACED: "Order Placed",
  ACCEPTED: "Restaurant Accepted",
  PREPARING: "Preparing Food",
  OUT_FOR_DELIVERY: "Out for Delivery",
  DELIVERED: "Delivered",
};

interface Props {
  cart: CartSnapshot | null;
  activeOrder: OrderSnapshot | null;
  orders: OrderSnapshot[];
  cancelling: boolean;
  onChangeQty: (dishId: string, newQty: number) => void;
  onCancelOrder: (orderId: string) => void;
  onQuickPrompt: (text: string) => void;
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
  const stageIdx = activeOrder ? activeOrder.stages.indexOf(activeOrder.status) : -1;

  return (
    <aside className="flex h-full flex-col border-l border-[#262B36] bg-[#13161D]">
      {/* LIVE CART SECTION */}
      <div className="flex items-center justify-between border-b border-[#262B36] px-4 py-3.5">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-[#FC8019]" />
          <h2 className="text-sm font-semibold text-white">Live Cart</h2>
        </div>
        {cart && !cart.is_empty && (
          <span className="rounded-full bg-[#FC8019]/15 px-2.5 py-0.5 text-xs font-semibold text-[#FC8019]">
            ₹{cart.total_amount}
          </span>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-5">
        {cart?.order_context && <OrderRequirements context={cart.order_context} />}
        {cart?.requires_delivery_address && !cart.conflicts.length && (
          <p className="text-xs text-amber-200">Enter a delivery address in {cart.order_context.city} when you preview your order.</p>
        )}
        {!!cart?.conflicts?.length && (
          <div role="alert" className="rounded-xl border border-rose-400/40 p-3 text-xs text-rose-200">
            <p className="font-semibold">Remove or replace before checkout</p>
            {cart.conflicts.map(c => (
              <button type="button" key={c.dish_id} onClick={() => onChangeQty(c.dish_id, 0)}
                className="mt-2 block text-left underline">Remove {c.name}</button>
            ))}
          </div>
        )}
        {!cart || cart.is_empty ? (
          <div className="rounded-2xl border border-dashed border-[#2A303E] bg-[#0F1115]/60 p-5 text-center">
            <ShoppingBag className="mx-auto h-7 w-7 text-slate-600 mb-2" />
            <p className="text-xs font-medium text-slate-300">Your cart is empty</p>
            <p className="mt-1 text-[11px] text-slate-500">
              Ask Genie in English or Hinglish to search & add safe dishes.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {cart.restaurant && (
              <div className="rounded-xl border border-[#262B36] bg-[#171B24] p-3">
                <div className="text-xs font-semibold text-white">{cart.restaurant.name}</div>
                <div className="mt-1 flex items-center gap-3 text-[11px] text-slate-400">
                  <span>{cart.restaurant.cuisine}</span>
                  <span className="inline-flex items-center gap-1 text-emerald-400">
                    <Clock className="h-3 w-3" /> {cart.eta_minutes} min ETA
                  </span>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {cart.items.map((item) => (
                <div
                  key={item.dish_id}
                  className="rounded-xl border border-[#262B36] bg-[#171B24] p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full shrink-0 ${
                            item.veg_type === "veg"
                              ? "bg-emerald-500"
                              : item.veg_type === "egg"
                              ? "bg-amber-400"
                              : "bg-rose-500"
                          }`}
                        />
                        <span className="text-xs font-medium text-slate-100 truncate">
                          {item.name}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-400">
                        <span>₹{item.unit_price}</span>
                        {item.spice_level >= 3 && (
                          <span className="inline-flex items-center gap-0.5 text-orange-400">
                            <Flame className="h-3 w-3" /> {item.spice_level}/5
                          </span>
                        )}
                        {item.jain_friendly && (
                          <span className="rounded bg-emerald-500/15 px-1 text-[10px] text-emerald-300">
                            Jain
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-1 rounded-lg border border-[#262B36] bg-[#0F1115] p-0.5">
                      <button
                        type="button"
                        onClick={() => onChangeQty(item.dish_id, item.quantity - 1)}
                        disabled={item.quantity > 1 && cart.conflicts?.some(c => c.dish_id === item.dish_id)}
                        className="rounded p-1 text-slate-300 hover:bg-white/10"
                        title="Decrease quantity"
                      >
                        {item.quantity <= 1 ? (
                          <Trash2 className="h-3 w-3 text-rose-400" />
                        ) : (
                          <Minus className="h-3 w-3" />
                        )}
                      </button>
                      <span className="min-w-[18px] text-center text-xs font-semibold text-white">
                        {item.quantity}
                      </span>
                      <button
                        type="button"
                        onClick={() => onChangeQty(item.dish_id, item.quantity + 1)}
                        disabled={cart.conflicts?.some(c => c.dish_id === item.dish_id)}
                        className="rounded p-1 text-slate-300 hover:bg-white/10"
                        title="Increase quantity"
                      >
                        <Plus className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex justify-between rounded-xl border border-[#262B36] bg-[#0F1115] p-3 text-sm font-semibold text-white">
              <span>To Pay</span>
              <span>₹{cart.total_amount}</span>
            </div>

            {cart.requires_high_value_confirmation && (
              <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-950/30 p-2.5 text-[11px] text-amber-200">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400 mt-0.5" />
                <span>High-value order (&gt; ₹2,000): Genie will require explicit double confirmation.</span>
              </div>
            )}

            {cart.exceeds_user_budget && !cart.requires_high_value_confirmation && (
              <div className="flex items-start gap-2 rounded-xl border border-orange-500/30 bg-orange-950/25 p-2.5 text-[11px] text-orange-200">
                <AlertTriangle className="h-4 w-4 shrink-0 text-orange-400 mt-0.5" />
                <span>Total ₹{cart.total_amount} is above your ₹{cart.user_budget} budget.</span>
              </div>
            )}

            <button
              type="button"
              onClick={() => onQuickPrompt("Preview my order so I can confirm it")}
              className="w-full rounded-xl bg-[#FC8019] py-2 text-xs font-semibold text-black hover:bg-[#ff9033] transition-colors"
            >
              Ask Genie to Preview &amp; Confirm
            </button>
          </div>
        )}

        {/* LIVE ORDER TRACKER (G3 SSE) */}
        {activeOrder && (
          <div className="space-y-2.5 border-t border-[#262B36] pt-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Package className="h-4 w-4 text-emerald-400" />
                <h3 className="text-xs font-semibold text-white">Live Order Tracker</h3>
              </div>
              <span className="font-mono text-[10px] text-slate-400">{activeOrder.order_id}</span>
            </div>

            <div className="rounded-xl border border-[#262B36] bg-[#171B24] p-3 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-white truncate">{activeOrder.restaurant_name}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    activeOrder.status === "CANCELLED"
                      ? "bg-rose-500/20 text-rose-300"
                      : activeOrder.status === "DELIVERED"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : "bg-[#FC8019]/20 text-[#FC8019]"
                  }`}
                >
                  {activeOrder.status}
                </span>
              </div>

              <p className="text-[11px] text-slate-400">Simulated stages progress faster than the estimated delivery time.</p>
              {activeOrder.status !== "CANCELLED" && (
                <div className="space-y-2">
                  {activeOrder.stages.map((st, idx) => {
                    const completed = idx <= stageIdx;
                    const isCurrent = idx === stageIdx;
                    return (
                      <div key={st} className="flex items-center gap-2.5 text-[11px]">
                        <span
                          className={`h-2.5 w-2.5 rounded-full shrink-0 ${
                            isCurrent
                              ? "bg-[#FC8019] ring-4 ring-[#FC8019]/25"
                              : completed
                              ? "bg-emerald-400"
                              : "bg-slate-700"
                          }`}
                        />
                        <span className={completed ? "text-slate-100 font-medium" : "text-slate-500"}>
                          {STAGE_LABELS[st] || st}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex items-center justify-between border-t border-[#262B36] pt-2 text-[11px] text-slate-400">
                <span>Total ₹{activeOrder.total_amount}</span>
                {activeOrder.remaining_eta_minutes > 0 && activeOrder.status !== "CANCELLED" && (
                  <span className="text-emerald-400">~{activeOrder.remaining_eta_minutes} min left</span>
                )}
              </div>

              {(activeOrder.status === "PLACED" || activeOrder.status === "ACCEPTED") && (
                <button
                  type="button"
                  disabled={cancelling}
                  onClick={() => onCancelOrder(activeOrder.order_id)}
                  className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/30 py-1.5 text-[11px] font-medium text-rose-300 hover:bg-rose-950/60"
                >
                  <XCircle className="h-3.5 w-3.5" /> {cancelling ? "Cancelling…" : "Cancel Order"}
                </button>
              )}
            </div>
          </div>
        )}

        {/* RECENT ORDERS */}
        {orders.length > 0 && (
          <div className="space-y-2 border-t border-[#262B36] pt-4">
            <h3 className="text-xs font-semibold text-slate-300">Past Orders</h3>
            <div className="space-y-1.5">
              {orders.slice(0, 4).map((o) => (
                <div
                  key={o.order_id}
                  className="rounded-lg border border-[#262B36] bg-[#0F1115] px-3 py-2 text-[11px]"
                >
                  <div className="flex justify-between text-slate-200 font-medium">
                    <span className="truncate">{o.restaurant_name}</span>
                    <span>₹{o.total_amount}</span>
                  </div>
                  <div className="mt-0.5 flex justify-between text-slate-500">
                    <span>{o.order_id}</span>
                    <span>{o.status}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
