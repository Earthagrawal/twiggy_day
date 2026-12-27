export interface UserProfile {
  id: string;
  email: string;
  name: string;
  city: string;
  address: string;
  lat: number;
  lng: number;
  diet: "veg" | "jain" | "eggetarian" | "nonveg" | string;
  allergens: string[];
  budget: number;
  is_eval_user?: boolean;
}

export interface CartItem {
  dish_id: string;
  name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
}

export interface OrderContext {
  city: string | null;
  recipient: "self" | "friend" | "shared";
  diet: string | null;
  allergens: string[] | null;
  budget: number | null;
  max_total: number | null;
  additional_preferences: string[];
  unknown: string[];
}

export interface CartSnapshot {
  requires_delivery_address?: boolean;
  order_context: OrderContext;
  conflicts: { dish_id: string; name: string; reasons: string[] }[];
  ok: boolean;
  is_empty: boolean;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
    distance_km: number;
    travel_minutes: number;
  } | null;
  items: CartItem[];
  subtotal: number;
  total_amount: number;
  eta_minutes: number;
  user_budget: number | null;
  exceeds_user_budget: boolean;
  requires_high_value_confirmation: boolean;
}

export interface OrderSnapshot {
  ok: boolean;
  order_id: string;
  status: string;
  stages: string[];
  restaurant_id: string;
  restaurant_name: string;
  items: {
    dish_id: string;
    dish_name: string;
    unit_price: number;
    quantity: number;
    line_total: number;
  }[];
  subtotal: number;
  total_amount: number;
  delivery_address: string;
  notes: string;
  eta_minutes: number;
  remaining_eta_minutes: number;
  placed_at: string;
  cancelled_at: string | null;
  cancel_reason: string | null;
}

export interface ToolTraceItem {
  id: string;
  name: string;
  args: Record<string, unknown>;
  result?: Record<string, unknown>;
  is_error?: boolean;
  latency_ms?: number;
  status?: "running" | "done";
}

export interface CheckoutApproval {
  id: string;
  second_step: boolean;
  preview: Pick<CartSnapshot, "order_context" | "subtotal" | "total_amount" |
    "eta_minutes" | "requires_high_value_confirmation"> & {
    restaurant: { name: string };
    items: Pick<CartItem, "dish_id" | "name" | "unit_price" | "quantity" | "line_total">[];
    delivery_address: string;
    repeat_of?: string;
    requires_delivery_address: boolean;
    notes: string;
    warnings: string[];
  };
}

export interface ChatMessageUI {
  repeat_approval_id?: string | null;
  approval?: CheckoutApproval | null;
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTrace: ToolTraceItem[];
  meta?: {
    latency_ms?: number;
    tool_calls_count?: number;
    est_cost_usd?: number;
  };
}

export interface SuggestionsPayload {
  meal_context: {
    ist_time: string;
    meal_slot: string;
    recommended_cuisines: string[];
    quick_prompts: string[];
  };
  preferences: {
    has_history: boolean;
    order_count?: number;
    favorite_restaurants?: string[];
    favorite_dishes?: {
      dish_id: string;
      dish_name: string;
      restaurant_name: string;
      times_ordered: number;
    }[];
  };
  quick_prompts: string[];
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (configured) return configured.replace(/\/+$/, "");
  if (typeof window !== "undefined") {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return "http://localhost:8000";
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function apiFetch<T>(
  path: string,
  opts: RequestInit & { token?: string } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    ...(opts.headers as Record<string, string> | undefined),
  };
  if (opts.token) {
    headers["Authorization"] = `Bearer ${opts.token}`;
  }
  if (opts.body && !(opts.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    signal: AbortSignal.timeout(path.includes("/voice/") ? 60000 : 15000),
    ...opts, headers,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = data?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : detail?.error || data?.error || `HTTP ${res.status}`;
    throw new ApiError(msg, res.status);
  }
  return res.json();
}

export async function createEvalSession(profile: {
  diet: string;
  allergens: string[];
  city: string;
  budget: number;
  address?: string;
  name?: string;
}): Promise<{ token: string; user_id: string; profile: UserProfile }> {
  return apiFetch("/api/eval/token", {
    method: "POST",
    body: JSON.stringify(profile),
  });
}

export async function signupUser(payload: {
  email: string;
  password: string;
  name: string;
  city: string;
  address: string;
  diet: string;
  allergens: string[];
  budget: number;
}): Promise<{ token: string; user: UserProfile }> {
  return apiFetch("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<{ token: string; user: UserProfile }> {
  return apiFetch("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchProfile(token: string): Promise<UserProfile> {
  const res = await apiFetch<{ ok: boolean; user: UserProfile }>("/api/profile", { token });
  return res.user;
}

export async function updateProfile(
  token: string,
  payload: Partial<Pick<UserProfile, "name" | "city" | "address" | "diet" | "allergens" | "budget">>
): Promise<UserProfile> {
  const res = await apiFetch<{ ok: boolean; user: UserProfile }>("/api/profile", {
    method: "PUT",
    token,
    body: JSON.stringify(payload),
  });
  return res.user;
}

export async function fetchCart(token: string): Promise<CartSnapshot> {
  return apiFetch("/api/cart", { token });
}

export async function mutateCartItem(
  token: string,
  dish_id: string,
  quantity: number,
  set_quantity = true
): Promise<CartSnapshot> {
  return apiFetch("/api/cart/items", {
    method: "POST",
    token,
    body: JSON.stringify({ dish_id, quantity, set_quantity }),
  });
}

export async function fetchOrders(token: string): Promise<OrderSnapshot[]> {
  const res = await apiFetch<{ ok: boolean; orders: OrderSnapshot[] }>("/api/orders", { token });
  return res.orders;
}

export async function cancelOrderApi(
  token: string,
  orderId: string,
  reason = "Cancelled from Genie Web UI"
): Promise<OrderSnapshot> {
  return apiFetch(`/api/orders/${orderId}/cancel`, {
    method: "POST",
    token,
    body: JSON.stringify({ reason }),
  });
}

export async function fetchSuggestions(token: string): Promise<SuggestionsPayload> {
  return apiFetch("/api/suggestions", { token });
}

export async function transcribeVoiceBlob(token: string, blob: Blob): Promise<string> {
  const form = new FormData();
  form.append("audio", blob, "voice.webm");
  const res = await apiFetch<{ ok: boolean; transcript: string }>("/api/voice/transcribe", {
    method: "POST",
    token,
    body: form,
  });
  return res.transcript;
}

export interface StreamCallbacks {
  onSession?: (data: { session_id: string; title: string }) => void;
  onToken?: (delta: string) => void;
  onToolCall?: (tc: { id: string; name: string; args: Record<string, unknown> }) => void;
  onToolResult?: (tr: ToolTraceItem) => void;
  onCartUpdated?: (cart: CartSnapshot) => void;
  onOrderPlaced?: (order: OrderSnapshot) => void;
  onDone?: (data: {
    repeat_approval_id?: string | null;
    approval?: CheckoutApproval | null;
    session_id: string;
    reply: string;
    tool_calls_count: number;
    latency_ms: number;
    est_cost_usd: number;
  }) => void;
  onError?: (err: string) => void;
}

export async function streamChatMessage(
  token: string,
  message: string,
  sessionId: string | null,
  callbacks: StreamCallbacks,
  signal?: AbortSignal,
  approvalId?: string,
  checkoutAddress?: string
): Promise<void> {
  const res = await fetch(`${getApiBaseUrl()}/api/chat/stream`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ message, session_id: sessionId, approval_id: approvalId, checkout_address: checkoutAddress }),
    signal,
  });

  if (!res.ok || !res.body) {
    const txt = await res.text().catch(() => "");
    callbacks.onError?.(txt || `Stream failed with status ${res.status}`);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) throw new Error("Chat ended before completion.");
    buffer += decoder.decode(value, { stream: true });

    const rawEvents = buffer.split("\n\n");
    buffer = rawEvents.pop() || "";

    for (const raw of rawEvents) {
      let eventName = "message";
      let dataStr = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataStr += line.slice(5).trim();
        }
      }
      if (!dataStr) continue;
      let parsed: any;
      try {
        parsed = JSON.parse(dataStr);
      } catch {
        continue;
      }

      if (eventName === "session") callbacks.onSession?.(parsed);
      else if (eventName === "token") callbacks.onToken?.(parsed.delta || "");
      else if (eventName === "tool_call") callbacks.onToolCall?.(parsed);
      else if (eventName === "tool_result") callbacks.onToolResult?.(parsed);
      else if (eventName === "cart_updated") callbacks.onCartUpdated?.(parsed);
      else if (eventName === "order_placed") callbacks.onOrderPlaced?.(parsed);
      else if (eventName === "done") {
        callbacks.onDone?.(parsed);
        return;
      } else if (eventName === "error") {
        callbacks.onError?.(parsed.error || "Unknown stream error");
        return;
      }
    }
  }
}

export async function subscribeOrderStream(
  token: string,
  orderId: string,
  onStatus: (order: OrderSnapshot) => void,
  signal: AbortSignal
): Promise<void> {
  const res = await fetch(`${getApiBaseUrl()}/api/orders/${orderId}/stream`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
  if (!res.ok || !res.body) throw new ApiError("Tracking unavailable", res.status);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (!signal.aborted) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      let ev = "";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) ev = line.slice(6).trim();
        if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (ev === "status" && data) {
        try {
          onStatus(JSON.parse(data));
        } catch {
          // ignore malformed chunk
        }
      }
    }
  }
}
