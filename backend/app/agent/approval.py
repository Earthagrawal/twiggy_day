"""Genie-only approval protocol. The model never supplies placement arguments."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Cart, CartContext, GenieApproval, OrderConfirmation, User, utcnow
from ..services import commerce


@dataclass
class Decision:
    reply: str = ""
    preview: dict | None = None
    second_step: bool = False
    placement: dict | None = None
    approved_preview: dict | None = None
    address_edit: dict | None = None


def approval_prompt(preview: dict, second_step: bool) -> str:
    total = preview["total_amount"]
    if preview.get("repeat_of"):
        return f"Repeat this order for another ₹{total:,}? Reply Okay to order again or No to keep just the original."
    if preview.get("requires_delivery_address"):
        return f"Enter the delivery address in {preview['order_context']['city']} on the checkout card to review this order."
    if second_step:
        quantity = sum(item["quantity"] for item in preview["items"])
        items = "item" if quantity == 1 else "items"
        return (
            f"High-value order: {quantity} {items} for ₹{total:,}. "
            f"Reply “Confirm ₹{total:,}” to place it, or No to cancel checkout."
        )
    if preview["requires_high_value_confirmation"]:
        return f"This order exceeds ₹2,000. Reply Yes to review ₹{total:,} once more before ordering."
    return f"Reply Yes to confirm the displayed address and place this order for ₹{total}, or No to cancel checkout."


async def begin_turn(
    db: AsyncSession, session_id: str, turn_id: str, message: str, approval_id: str | None,
    *, user: User, editing_address: bool = False,
) -> Decision:
    # Caller has resolved session ownership and flushed the chat session update.
    # Rotate the receipt before any network I/O, even for edits and abandoned turns.
    state = await db.get(GenieApproval, session_id)
    preview = state.preview if state else None
    second = bool(state and state.second_step)
    matches = bool(state and state.turn_id == approval_id)
    text = re.sub(r"\s+", " ", message.casefold().strip()).rstrip(".!").strip()
    yes = text in {"yes", "yes please", "yes, please", "yes, place it", "yes, go ahead",
                   "confirm", "confirm order", "place the order", "haan", "haan kar do", "haan, kar do"}
    amount_reply = re.fullmatch(r"confirm\s*₹?\s*([0-9][0-9,.]*)", text)
    decline = text in {"no", "no, wait", "wait", "cancel", "cancel checkout", "actually, forget it"}
    stale = Decision("I need a fresh cart preview. Ask me to preview your cart before confirming.")
    if preview and "_submitted" in preview:
        # This private receipt survives the MCP call. A retry can only look up
        # the outcome of this exact submission, never authorize another spend.
        bill = preview["_bill"]
        retry = yes or amount_reply or text in {"ok", "okay", "order again"}
        if approval_id == preview["_submitted"] and not editing_address and retry:
            order = await commerce.order_for_confirmation(db, user.id, bill["confirmation_id"])
            if not order:
                return Decision("Confirmation already submitted. Check your orders for the result.")
            if order.status == "CANCELLED":
                return Decision(f"Order {order.id} was cancelled. Please start a fresh order.")
            reply = f"Order {order.id} was already placed."
            if bill["requires_high_value_confirmation"] or bill.get("repeat_of"):
                return Decision(reply)
            state.turn_id = turn_id
            offer = {**bill, "repeat_of": order.id}
            state.preview = {**preview, "_bill": offer}
            return Decision(reply, offer)
        if bill.get("repeat_of") and matches:
            if decline or editing_address:
                state.turn_id, state.preview = turn_id, None
                return Decision("No additional order placed. The original order is unchanged.")
            if yes or text in {"ok", "okay", "repeat order"}:
                state.turn_id, state.preview = turn_id, None
                try:
                    fresh = await commerce.prepare_repeat(db, user, bill, preview["_context"])
                except commerce.CommerceError as exc:
                    return Decision(exc.message)
                return await _submit(db, user, state, approval_id, fresh, False)
        preview = None
    if approval_id and not matches:
        return Decision("First confirmation already received.") if second else stale
    if (editing_address or yes or amount_reply or (preview and decline)) and (not matches or not preview):
        return stale
    if state:
        state.turn_id, state.preview, state.second_step = turn_id, None, False
    else:
        db.add(GenieApproval(session_id=session_id, turn_id=turn_id))

    ambiguous = text in {
        "ok", "okay", "looks good", "seems good", "let's go", "okay seems good, let's go",
        "okay, seems good, let's go", "okay, seems good", "go ahead", "sure", "yes yes, confirmed",
    }
    if not preview or not (editing_address or yes or amount_reply or decline or ambiguous):
        return Decision()  # A new question or edit ends this approval opportunity.

    if not matches:
        return stale
    if preview.get("requires_delivery_address"):
        if editing_address:
            return Decision(address_edit=preview)
        if decline:
            return Decision("Checkout cancelled. Your cart is unchanged.")
        return Decision("No order placed.", preview)
    conf = await db.get(OrderConfirmation, preview["confirmation_id"])
    if (not conf or conf.user_id != user.id or conf.used_at or conf.invalidated_at
            or conf.total_amount != preview["total_amount"] or conf.notes != preview["notes"]
            or conf.delivery_address != preview["delivery_address"]):
        return stale
    expiry = conf.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= utcnow():
        return stale
    if editing_address:
        # Retire the old destination even if the replacement needs correction.
        conf.invalidated_at = utcnow()
        return Decision(address_edit=preview)
    if decline:
        conf.invalidated_at = utcnow()
        return Decision("Checkout cancelled. Your cart is unchanged.")
    if second:
        # Accept only the exact amount, with optional correctly grouped thousands.
        if not amount_reply or amount_reply[1] not in {str(conf.total_amount), f"{conf.total_amount:,}"}:
            return Decision("No order placed. Please check the final amount.", preview, True)
    elif not yes:
        return Decision("I haven't placed the order.", preview, second)
    return await _submit(db, user, state, approval_id, preview, second)


async def _submit(db: AsyncSession, user: User, state: GenieApproval, approval_id: str,
                  preview: dict, second: bool) -> Decision:
    context = await db.scalar(select(CartContext.data).join(Cart).where(Cart.user_id == user.id))
    state.preview = {"_submitted": approval_id, "_bill": preview, "_context": context or {}}
    return Decision(placement={
        "confirmation_id": preview["confirmation_id"],
        "confirm_high_value": second and preview["requires_high_value_confirmation"],
        "notes": preview["notes"],
    }, approved_preview=preview)


async def arm_preview(db: AsyncSession, session_id: str, turn_id: str, preview: dict, second: bool):
    if preview.get("repeat_of"):
        # The offer and its private context were already saved in begin_turn.
        return {"id": turn_id, "preview": preview, "second_step": False}
    # A slower older turn must never revive its preview after a newer message.
    result = await db.execute(
        update(GenieApproval)
        .where(GenieApproval.session_id == session_id, GenieApproval.turn_id == turn_id)
        .values(preview=preview, second_step=second)
    )
    if result.rowcount == 1:
        return {"id": turn_id, "preview": preview, "second_step": second}
    return None
