"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp, ArrowUpRight, CheckCircle2, ChevronDown, Clock, Loader2,
  MapPin, Mic, MicOff, Plus, ShieldCheck, ShoppingBag, Sparkles, User as UserIcon,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  cancelOrderApi,
  ApiError,
  createEvalSession,
  fetchCart,
  fetchOrders,
  fetchProfile,
  fetchSuggestions,
  mutateCartItem,
  streamChatMessage,
  subscribeOrderStream,
  transcribeVoiceBlob,
  type CartSnapshot,
  type ChatMessageUI,
  type OrderSnapshot,
  type SuggestionsPayload,
  type UserProfile,
} from "@/lib/api";
import { AuthProfileModal } from "@/components/AuthProfileModal";
import { CartAndOrdersPanel } from "@/components/CartAndOrdersPanel";
import { ToolTraceCard } from "@/components/ToolTraceCard";
import { CheckoutCard } from "@/components/CheckoutCard";
import { OrderRequirements } from "@/components/OrderRequirements";

const TOKEN_STORAGE_KEY = "twiggy_genie_token";

function terminal(order: OrderSnapshot) {
  return order.status === "CANCELLED" || order.status === "DELIVERED";
}

function plainReply(text: string) {
  return text.replace(/^#{1,6}\s+/gm, "").replace(/^\s*[*-] /gm, "• ")
    .replace(/(\*\*|__|`|\*)([^\n]+?)\1/g, "$2");
}

function speakReply(text: string) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const clean = text
    .replace(/[*_`#>]/g, "")
    .replace(/\n+/g, ". ")
    .slice(0, 420);
  const utter = new SpeechSynthesisUtterance(clean);
  const voices = window.speechSynthesis.getVoices();
  const indianVoice = voices.find((v) => v.lang === "en-IN" || v.lang === "hi-IN");
  if (indianVoice) utter.voice = indianVoice;
  utter.rate = 0.9;
  window.speechSynthesis.speak(utter);
}

export default function GeniePage() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageUI[]>([]);
  const pending = messages.at(-1)?.approval;
  const [editingId, setEditingId] = useState<string | null>(null);
  const editingAddress = !!pending && (pending.preview.requires_delivery_address || editingId === pending.id);
  const [cart, setCart] = useState<CartSnapshot | null>(null);
  const [orders, setOrders] = useState<OrderSnapshot[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestionsPayload | null>(null);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLInputElement>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<BlobPart[]>([]);

  const [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const [expired, setExpired] = useState(false);
  const [trackingEpoch, setTrackingEpoch] = useState(0);
  const refreshId = useRef(0);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 5500);
    return () => clearTimeout(timer);
  }, [notice]);

  const restore = useCallback(async (tok: string) => {
    const id = ++refreshId.current;
    const current = () => id === refreshId.current && localStorage.getItem(TOKEN_STORAGE_KEY) === tok;
    try {
      const [prof, crt, ords] = await Promise.all([fetchProfile(tok), fetchCart(tok), fetchOrders(tok)]);
      if (!current()) return;
      setUser(prof);
      setCart(crt);
      setOrders(ords);
      setToken(tok);
      setTrackingEpoch(n => n + 1);
      setBootError(null);
      setExpired(false);
      void fetchSuggestions(tok).then(s => { if (current()) setSuggestions(s); }).catch(() => {});
      return ords;
    } catch (err) {
      if (!current()) return;
      if (err instanceof ApiError && err.status === 401) {
        setToken(null);
        setUser(null);
        setOrders([]);
        setCart(null);
        setMessages([]);
        setSessionId(null);
        setSuggestions(null);
        setExpired(true);
        setBootError("Session expired. Sign in or choose a new guest profile.");
      } else {
        setBootError("Couldn’t refresh your cart and orders. Your session is saved.");
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        const saved = localStorage.getItem(TOKEN_STORAGE_KEY);
        if (saved) return await restore(saved);
        if (localStorage.getItem("twiggy_signed_out")) {
          setExpired(true);
          setBootError("Signed out on this device.");
          return;
        }
        const created = await createEvalSession({
          name: "Genie Guest", city: "Bengaluru", address: "Indiranagar, Bengaluru",
          diet: "veg", allergens: ["peanut"], budget: 500,
        });
        if (cancelled || localStorage.getItem(TOKEN_STORAGE_KEY)) return;
        localStorage.setItem(TOKEN_STORAGE_KEY, created.token);
        await restore(created.token);
      } catch {
        if (!cancelled) setBootError("Couldn’t start Twiggy. Check your connection.");
      }
    }
    const reloadAccount = (e: StorageEvent) => {
      if (e.key === TOKEN_STORAGE_KEY || e.key === null) window.location.reload();
    };
    const reconnect = () => setRetry(n => n + 1);
    window.addEventListener("storage", reloadAccount);
    window.addEventListener("online", reconnect);
    void boot();
    return () => {
      cancelled = true;
      refreshId.current++;
      window.removeEventListener("storage", reloadAccount);
      window.removeEventListener("online", reconnect);
    };
  }, [restore, retry]);

  // Auto-scroll chat feed
  useEffect(() => {
    if (messages.length) {
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      messagesEndRef.current?.scrollIntoView({ behavior: reducedMotion ? "instant" : "smooth" });
    }
  }, [messages]);

  const activeOrder = orders.find(o => !terminal(o)) ?? orders[0];
  const trackingId = activeOrder && !terminal(activeOrder) ? activeOrder.order_id : null;

  useEffect(() => {
    if (!token || !trackingId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let finished = false;
    async function follow(tok: string, id: string) {
      try {
        await subscribeOrderStream(tok, id, updated => {
          if (controller.signal.aborted || updated.order_id !== id) return;
          finished = terminal(updated);
          setOrders(prev => prev.map(o => o.order_id === id && !terminal(o) ? updated : o));
        }, controller.signal);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401 && !controller.signal.aborted) {
          await restore(tok);
          return;
        }
      }
      if (!finished && !controller.signal.aborted) {
        timer = setTimeout(() => follow(tok, id), 3000);
      }
    }
    void follow(token, trackingId);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [token, trackingId, trackingEpoch, restore]);

  const handleAuthSuccess = (newToken: string, newUser: UserProfile) => {
    localStorage.removeItem("twiggy_signed_out");
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    if (newToken !== token || newUser.id !== user?.id) {
      window.location.reload();
      return;
    }
    setUser(newUser);
    setSessionId(null);
    setMessages([]);
    void restore(newToken);
  };

  const handleSend = async (overrideText?: string, checkoutAddress?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text || !token || sending) return;

    setInput("");
    setSending(true);

    const userMsgId = `u_${Date.now()}`;
    const asstMsgId = `a_${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text, toolTrace: [] },
      { id: asstMsgId, role: "assistant", content: "", toolTrace: [] },
    ]);

    let outcome = "";
    let unknown = false;
    try {
      await streamChatMessage(token, text, sessionId, {
        onSession: (s) => setSessionId(s.session_id),
        onToken: (delta) => {
          setMessages((prev) =>
            prev.map((m) => (m.id === asstMsgId ? { ...m, content: m.content + delta } : m))
          );
        },
        onToolCall: (tc) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
                    toolTrace: [
                      ...m.toolTrace,
                      { id: tc.id, name: tc.name, args: tc.args, status: "running" },
                    ],
                  }
                : m
            )
          );
        },
        onToolResult: (tr) => {
          if (tr.result?.error_code === "CHECKOUT_UNKNOWN") unknown = true;
          if (tr.name === "cancel_order") {
            if (tr.result?.ok && tr.result.status === "CANCELLED") {
              const cancelled = tr.result as unknown as OrderSnapshot;
              setOrders(prev => prev.map(o => o.order_id === cancelled.order_id ? cancelled : o));
              outcome = "Order cancelled · " + cancelled.order_id;
              setNotice({ text: outcome });
            } else {
              setNotice({ text: String(tr.result?.error || "Couldn’t confirm cancellation."), error: true });
              void restore(token);
            }
          }
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
                    toolTrace: m.toolTrace.map((item) =>
                      item.id === tr.id ? { ...tr, status: "done" } : item
                    ),
                  }
                : m
            )
          );
        },
        onCartUpdated: (freshCart) => setCart(freshCart),
        onOrderPlaced: (ord) => {
          refreshId.current++;
          outcome = "Order confirmed · " + ord.order_id;
          setNotice({ text: outcome });
          setOrders((prev) => [ord, ...prev.filter((o) => o.order_id !== ord.order_id)]);
        },
        onDone: (meta) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
                    content: meta.reply || m.content,
                    approval: meta.approval,
                    repeat_approval_id: meta.repeat_approval_id,
                    meta: {
                      latency_ms: meta.latency_ms,
                      tool_calls_count: meta.tool_calls_count,
                      est_cost_usd: meta.est_cost_usd,
                    },
                  }
                : m
            )
          );
          if (ttsEnabled && meta.reply) speakReply(meta.reply);
        },
        onError: () => { unknown = true; },
      }, AbortSignal.timeout(120000), pending?.id ?? (/^order again$/i.test(text) ? messages.at(-1)?.repeat_approval_id ?? undefined : undefined), checkoutAddress);
      if (unknown) throw new Error("Incomplete turn");
    } catch {
      const refreshed = await restore(token);
      const status = refreshed ? "Cart and orders refreshed. Check them before retrying."
        : "Couldn’t verify the latest cart and orders. Reconnect before retrying.";
      setMessages((prev) => prev.map((m) => m.id === asstMsgId
        ? { ...m, content: (outcome || "Reply interrupted.") + " " + status,
            toolTrace: m.toolTrace.filter(t => t.status !== "running"), approval: null }
        : m));
    } finally {
      setSending(false);
    }
  };

  const handleToggleVoice = async () => {
    if (!token) return;
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setRecording(false);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      audioChunksRef.current = [];

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
        setTranscribing(true);
        try {
          const transcript = await transcribeVoiceBlob(token, blob);
          if (transcript) {
            setInput(transcript);
            // Require a deliberate send before a transcription can authorize payment.
            if (!pending) await handleSend(transcript);
          }
        } catch (e: any) {
          alert(e.message || "Voice transcription failed.");
        } finally {
          setTranscribing(false);
        }
      };

      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch {
      alert("Microphone permission denied or unavailable in this browser.");
    }
  };

  const handleCartQty = async (dishId: string, newQty: number) => {
    if (!token) return;
    try {
      const updated = await mutateCartItem(token, dishId, Math.max(0, newQty), true);
      setMessages((prev) => prev.map((m) => m.approval ? { ...m, approval: null } : m));
      setCart(updated);
    } catch (error) {
      alert(error instanceof Error ? error.message : "Could not update the cart.");
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    if (!token || cancelling) return;
    setCancelling(true);
    try {
      const updated = await cancelOrderApi(token, orderId);
      if (updated.status !== "CANCELLED" || updated.order_id !== orderId) throw new Error();
      refreshId.current++;
      setOrders((prev) => prev.map((o) => (o.order_id === orderId ? updated : o)));
      setNotice({ text: "Order cancelled · " + orderId });
    } catch (e) {
      const latest = await restore(token);
      if (latest?.some(o => o.order_id === orderId && o.status === "CANCELLED")) {
        setNotice({ text: "Order cancelled · " + orderId });
      } else {
        setNotice({ text: e instanceof ApiError ? e.message : "Cancellation unconfirmed. Check your orders.", error: true });
      }
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <header className="flex items-center justify-between gap-2 border-b border-twiggy-line bg-white px-4 pb-2 pt-[calc(.5rem+env(safe-area-inset-top))] sm:px-7 sm:pb-4 sm:pt-[calc(1rem+env(safe-area-inset-top))]">
        <div className="flex shrink-0 items-center gap-2">
          <img src="/genie.svg" alt="" className="size-9 sm:size-11" />
          <span className="font-display text-xl font-bold tracking-[-.045em] sm:text-2xl">Twiggy <em className="text-twiggy-orange">Genie</em></span>
        </div>
        <div className="flex min-w-0 items-center gap-1 sm:gap-4">
          {user && <button onClick={() => setProfileOpen(true)}
            className="hidden min-h-11 min-w-0 items-center gap-2 rounded-xl px-2 text-sm font-medium hover:bg-twiggy-cream sm:flex">
            <MapPin className="size-4 shrink-0 text-twiggy-orange"/>
            <span>{user.city}</span>
            <span className="hidden min-w-0 items-center gap-2 border-l border-twiggy-line pl-3 text-[13px] lg:flex">
              <ShieldCheck className="size-4 shrink-0 text-emerald-700"/>
              <span className="capitalize">{user.diet}</span>
              {!!user.allergens.length && <span className="truncate">· No {user.allergens.join(", ").replaceAll("_"," ")}</span>}
              <span className="shrink-0">· ₹{user.budget}</span>
            </span>
            <ChevronDown className="size-4 shrink-0 text-twiggy-muted"/>
          </button>}
          <button onClick={() => { setSessionId(null); setMessages([]); }} disabled={sending}
            title="Start new chat" aria-label="Start new chat"
            className="flex h-11 shrink-0 items-center justify-center gap-2 rounded-full border-twiggy-line px-3 text-sm font-semibold hover:bg-twiggy-cream sm:border sm:px-4">
            <Plus className="size-4"/><span className="hidden sm:inline">New chat</span>
          </button>
          <button onClick={() => setProfileOpen(true)} aria-label="Profile & Token" title="Profile & Token"
            className="flex min-h-11 shrink-0 items-center gap-2 text-sm font-semibold">
            <span className="grid size-10 place-items-center rounded-full bg-twiggy-peach text-twiggy-orange">
              {user?.name?.trim().split(/\s+/).slice(0,2).map(n => Array.from(n)[0]).join("").toUpperCase() || <UserIcon className="size-5"/>}
            </span>
            <span className="hidden md:inline">Profile &amp; Token</span>
          </button>
        </div>
      </header>

      {bootError && (
        <div role="alert" className="border-b border-rose-200 bg-rose-50 px-5 py-3 text-center text-sm text-rose-900">
          {bootError}
          <button className="ml-3 font-bold underline" onClick={() => expired ? setProfileOpen(true) : setRetry(n => n + 1)}>
            {expired ? "Sign in" : "Retry"}
          </button>
        </div>
      )}
      {notice && (
        <div role="status" className={`flex items-center justify-center gap-2 px-3 py-2 text-sm ${notice.error
          ? "bg-rose-50 text-rose-900" : "bg-emerald-50 text-emerald-900"}`}>
          {!notice.error && <CheckCircle2 className="h-4 w-4" />}{notice.text}
        </div>
      )}

      {/* MAIN TWO-COLUMN WORKSPACE */}
      <div className="grid flex-1 min-h-0 grid-rows-[minmax(0,1fr)] grid-cols-1 lg:grid-cols-[minmax(0,1fr)_370px]">
        {/* LEFT: STREAMING GENIE CHAT */}
        <main className={`min-h-0 flex-col ${panelOpen ? "hidden lg:flex" : "flex"}`}>
          {cart?.order_context && (cart.order_context.max_total != null || cart.order_context.recipient !== "self" || cart.conflicts?.length > 0) && (
            <div className="max-h-36 overflow-y-auto px-4 pt-2 lg:hidden">
              <OrderRequirements context={cart.order_context} />
              {cart.conflicts.map(item => (
                <button key={item.dish_id} onClick={() => handleCartQty(item.dish_id, 0)}
                  className="py-2 pr-2 text-xs text-rose-700 underline">Remove {item.name} to resolve conflict</button>
              ))}
            </div>
          )}
          <div className="flex flex-1 flex-col overflow-y-auto px-4 py-3 sm:py-5 md:px-8">
            <div className={messages.length ? "mx-auto w-full max-w-3xl space-y-5" : "m-auto w-full max-w-3xl"}>
              {messages.length === 0 && (
                <section className="text-center">
                  <div className="feast" aria-hidden="true">
                    <span/><span/><span/>
                  </div>
                  <h1 className="font-display text-[clamp(1.65rem,8.5vw,2.4rem)] font-semibold leading-[1.1] tracking-[-.045em] sm:text-[clamp(2.4rem,4vw,3.8rem)]">
                    What are you <em className="text-twiggy-orange">craving?</em>
                  </h1>
                  <p className="mx-auto mt-3 max-w-md text-balance text-sm leading-relaxed text-twiggy-muted sm:mt-4 sm:text-base">
                    Type or speak in English or Hinglish. <br/>
                    I’ll check your diet, allergies and budget.
                  </p>
                  {user && <button onClick={() => setProfileOpen(true)}
                    className="mx-auto mt-1 flex min-h-11 flex-wrap items-center justify-center gap-x-1.5 rounded-2xl text-xs font-medium hover:bg-white sm:text-sm lg:hidden">
                    <ShieldCheck className="size-4 text-emerald-700"/>
                    <span className="sm:hidden">{user.city} · </span>
                    <span className="capitalize">{user.diet}</span>
                    {!!user.allergens.length && <span>· No {user.allergens.join(", ").replaceAll("_"," ")}</span>}
                    <span>· ₹{user.budget}</span><ChevronDown className="size-3.5"/>
                  </button>}
                  <div className="mb-2 mt-3 flex items-center gap-2 text-sm font-semibold sm:mb-3 sm:mt-7 lg:mt-12">
                    <Sparkles className="size-4 text-twiggy-orange"/>
                    {suggestions ? suggestions.meal_context.meal_slot + " ideas" : "Try asking"}
                    {suggestions && <span className="ml-auto flex items-center gap-1 text-xs font-normal text-twiggy-muted">
                      <Clock className="size-3.5"/>{suggestions.meal_context.ist_time}
                    </span>}
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2 sm:gap-3">
                    {(suggestions?.quick_prompts || [
                      "Order something spicy under ₹300 that arrives in 30 minutes",
                      "Bhai kuch spicy veg bhej do under ₹300",
                    ]).map(prompt => (
                      <button key={prompt} onClick={() => handleSend(prompt)} disabled={!token}
                        className="flex min-h-11 items-center justify-between gap-3 rounded-2xl border border-twiggy-line bg-white px-4 py-2.5 text-left text-sm font-medium leading-5 shadow-sm transition-colors hover:border-orange-300 sm:p-5 sm:odd:last:col-span-2">
                        {prompt}<ArrowUpRight className="size-4 shrink-0 text-twiggy-orange"/>
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "assistant" && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center">
                      <img src="/genie.svg" alt="Genie" className="size-7" />
                    </div>
                  )}

                  <div
                    className={`min-w-0 max-w-[90%] [overflow-wrap:anywhere] space-y-2 ${
                      msg.approval === pending && pending ? "w-full sm:max-w-lg" : ""
                    }`}
                  >
                    {msg.role === "assistant" && msg.toolTrace.length > 0 && (
                      <div className="space-y-1.5">
                        {msg.toolTrace.map((t) => (
                          <ToolTraceCard key={t.id} trace={t} />
                        ))}
                      </div>
                    )}

                    <div
                      className={`rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                        msg.role === "user"
                          ? "bg-twiggy-peach text-twiggy-ink font-medium"
                          : "border border-twiggy-line bg-white text-twiggy-ink"
                      }`}
                    >
                      {(msg.role === "assistant" ? plainReply(msg.content) : msg.content) || (
                        <span className="inline-flex items-center gap-2 text-xs text-twiggy-muted">
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-twiggy-orange" />
                          Genie is checking Twiggy MCP tools...
                        </span>
                      )}
                    </div>

                    {msg.repeat_approval_id && msg === messages.at(-1) && (
                      <button type="button" disabled={sending || recording || transcribing}
                        className="mt-2 min-h-11 rounded-xl border border-twiggy-line bg-white px-4 py-2 text-sm font-semibold hover:border-twiggy-orange"
                        onClick={() => handleSend("Order again")}>Order again</button>
                    )}
                    {msg.approval && msg.approval === pending && (
                      <CheckoutCard approval={msg.approval} disabled={sending || recording || transcribing}
                        editing={editingAddress} onEditingChange={(edit) => setEditingId(edit ? msg.approval!.id : null)}
                        onAddress={(address) => handleSend("Review this delivery address", address)}
                        onReply={handleSend} onEdit={() => composer.current?.focus()} />
                    )}

                    {msg.role === "assistant" && msg.meta && (
                      <div className="flex flex-wrap items-center gap-2 px-1 text-xs text-twiggy-muted">
                        <span className="inline-flex items-center gap-1 text-emerald-700">
                          <ShieldCheck className="h-3 w-3" /> Guardrails verified
                        </span>
                        <span>{msg.meta.tool_calls_count} MCP {msg.meta.tool_calls_count === 1 ? "call" : "calls"}</span>
                        <span>{(msg.meta.latency_ms || 0) / 1000}s</span>
                      </div>
                    )}
                  </div>

                  {msg.role === "user" && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-white text-twiggy-muted">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* COMPOSER */}
          <div className="px-3 pb-3 pt-2 md:px-8 md:pb-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="composer mx-auto flex max-w-3xl items-center rounded-[24px] border border-twiggy-line bg-white p-2 sm:p-3"
            >
              <button
                type="button"
                onClick={() => setTtsEnabled((v) => !v)}
                className={`grid size-11 shrink-0 place-items-center rounded-full transition-colors ${
                  ttsEnabled
                    ? "bg-twiggy-peach text-twiggy-orange"
                    : "text-twiggy-muted hover:bg-twiggy-cream"
                }`}
                aria-pressed={ttsEnabled}
                title={ttsEnabled ? "Voice reply ON" : "Enable voice reply (TTS)"}
                aria-label={ttsEnabled ? "Disable voice reply" : "Enable voice reply"}
              >
                {ttsEnabled ? <Volume2 className="size-[19px]" /> : <VolumeX className="size-[19px]" />}
              </button>

              <button
                type="button"
                onClick={handleToggleVoice}
                disabled={sending || transcribing || editingAddress || !token}
                className={`grid size-11 shrink-0 place-items-center rounded-full transition-colors ${
                  recording
                    ? "bg-rose-100 text-rose-700 motion-safe:animate-pulse"
                    : "text-twiggy-muted hover:bg-twiggy-cream"
                }`}
                aria-pressed={recording}
                title={recording ? "Stop & transcribe voice" : "Speak in English or Hinglish"}
              >
                {transcribing ? (
                  <Loader2 className="h-4 w-4 animate-spin text-twiggy-orange" />
                ) : recording ? (
                  <MicOff className="size-[19px]" />
                ) : (
                  <Mic className="size-[19px]" />
                )}
              </button>

              <input
                ref={composer}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending || editingAddress || !token}
                placeholder={
                  recording
                    ? "Listening…"
                    : editingAddress ? "Edit address"
                    : pending?.second_step ? `Confirm ₹${pending.preview.total_amount}`
                    : pending ? "Yes, No or edit…" : "Ask Genie…"
                }
                aria-label="Message Genie" className="h-11 min-w-0 flex-1 px-1 bg-transparent text-base placeholder:text-stone-500 focus:outline-none sm:px-3"
              />

              <button
                type="submit"
                disabled={sending || editingAddress || !input.trim() || !token}
                aria-label="Send" className="grid size-11 shrink-0 place-items-center rounded-full bg-twiggy-orange text-white hover:bg-orange-800 disabled:bg-[#eb714a]"
              >
                {sending ? <Loader2 className="size-5 motion-safe:animate-spin" /> : <ArrowUp className="size-5" />}
              </button>
            </form>
            <p className="mt-2 text-center text-xs text-twiggy-muted sm:mt-3">
              <span className="hidden sm:inline">You can inspect each MCP tool call in chat. </span>
              You’ll review every order before it’s placed.
            </p>
          </div>
        </main>

        {/* RIGHT: LIVE CART + LIVE ORDER TRACKER */}
        <div className={`min-h-0 ${panelOpen ? "block" : "hidden lg:block"}`}>
          <CartAndOrdersPanel
            cart={cart}
            activeOrder={activeOrder}
            orders={orders}
            cancelling={cancelling}
            onChangeQty={handleCartQty}
            onCancelOrder={handleCancelOrder}
            onQuickPrompt={(txt) => { setPanelOpen(false); handleSend(txt); }}
          />
        </div>
      </div>

      {token && <button type="button" aria-expanded={panelOpen}
        className="lg:hidden flex items-center justify-between bg-twiggy-ink text-white px-5 py-3 pb-[calc(12px+env(safe-area-inset-bottom))] text-sm font-semibold"
        onClick={() => setPanelOpen(open => !open)}>
        <span className="flex items-center gap-2"><ShoppingBag className="size-4"/>{panelOpen ? "Back to chat" : "View cart & orders"}</span>
        <span>{cart && !cart.is_empty ? "₹" + cart.total_amount : trackingId ? "Track order" : ""}</span>
      </button>}
      {profileOpen && <AuthProfileModal
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        token={token}
        user={user}
        onAuthSuccess={handleAuthSuccess}
        onSignOut={() => {
          localStorage.setItem("twiggy_signed_out", "1");
          localStorage.removeItem(TOKEN_STORAGE_KEY);
          window.location.reload();
        }}
      />}
    </div>
  );
}
