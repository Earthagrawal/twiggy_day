"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bot,
  CheckCircle2,
  Clock,
  Loader2,
  Mic,
  MicOff,
  PlusCircle,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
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
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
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
    <div className="flex h-dvh flex-col overflow-hidden bg-[#0F1115]">
      {/* HEADER BAR */}
      <header className="flex items-center justify-between border-b border-[#262B36] bg-[#13161D] px-2 sm:px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#FC8019] to-amber-500 text-black font-black shadow-lg shadow-[#FC8019]/20">
            TG
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-white">Twiggy Genie</h1>
              <span className="hidden sm:inline rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                MCP Live
              </span>
            </div>
            <p className="hidden sm:block text-[11px] text-slate-400">
              Safe AI food ordering · Code-enforced guardrails
            </p>
          </div>
        </div>

        {/* Active User Profile Badges + Controls */}
        <div className="flex items-center gap-2">
          {user && (
            <button
              type="button"
              onClick={() => setProfileOpen(true)}
              className="hidden md:flex items-center gap-2 rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-1.5 text-xs hover:border-[#FC8019]/60 transition-colors"
            >
              <span className="text-slate-400">Profile</span>
              <span className="font-medium text-white">{user.city}</span>
              <span className="text-slate-600">•</span>
              <span className="uppercase text-[10px] font-semibold text-emerald-400">{user.diet}</span>
              {user.allergens.length > 0 && (
                <>
                  <span className="text-slate-600">•</span>
                  <span className="text-rose-300">No {user.allergens.join(", ")}</span>
                </>
              )}
              <span className="text-slate-600">•</span>
              <span className="text-amber-300">₹{user.budget}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => {
              setSessionId(null);
              setMessages([]);
            }}
            className="rounded-xl border border-[#262B36] bg-[#0F1115] p-2 text-slate-400 hover:text-white"
            title="Start new chat"
            disabled={sending}
          >
            <PlusCircle className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={() => setProfileOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-xs font-medium text-slate-200 hover:border-[#FC8019]/60"
          >
            <Settings2 className="h-3.5 w-3.5 text-[#FC8019]" />
            <span className="hidden sm:inline">Profile &amp; Token</span>
            <span className="sr-only sm:hidden">Profile</span>
          </button>
        </div>
      </header>

      {bootError && (
        <div role="alert" className="bg-rose-950/70 border-b border-rose-500/40 px-5 py-2 text-xs text-rose-200">
          {bootError}
          <button className="ml-3 font-bold underline" onClick={() => expired ? setProfileOpen(true) : setRetry(n => n + 1)}>
            {expired ? "Sign in" : "Retry"}
          </button>
        </div>
      )}
      {notice && (
        <div role="status" className={`flex items-center justify-center gap-2 px-3 py-2 text-sm ${notice.error
          ? "bg-rose-950 text-rose-200" : "bg-emerald-950 text-emerald-200"}`}>
          {!notice.error && <CheckCircle2 className="h-4 w-4" />}{notice.text}
        </div>
      )}

      {/* MAIN TWO-COLUMN WORKSPACE */}
      <div className="grid flex-1 min-h-0 grid-rows-[minmax(0,1fr)] grid-cols-1 lg:grid-cols-[minmax(0,1fr)_340px]">
        {/* LEFT: STREAMING GENIE CHAT */}
        <main className={`min-h-0 flex-col ${panelOpen ? "hidden lg:flex" : "flex"}`}>
          {cart?.order_context && (cart.order_context.max_total != null || cart.order_context.recipient !== "self" || cart.conflicts?.length > 0) && (
            <div className="max-h-36 overflow-y-auto px-4 pt-2 lg:hidden">
              <OrderRequirements context={cart.order_context} />
              {cart.conflicts.map(item => (
                <button key={item.dish_id} onClick={() => handleCartQty(item.dish_id, 0)}
                  className="py-2 pr-2 text-xs text-rose-300 underline">Remove {item.name} to resolve conflict</button>
              ))}
            </div>
          )}
          <div className="flex-1 overflow-y-auto px-4 py-6 md:px-8">
            <div className="mx-auto max-w-3xl space-y-5">
              {messages.length === 0 && (
                <div className="rounded-2xl border border-[#262B36] bg-[#13161D] p-6 space-y-4">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center gap-2 text-[#FC8019]">
                      <Sparkles className="h-5 w-5" />
                      <span className="text-sm font-semibold">
                        {suggestions?.meal_context.meal_slot || "Meal"} Genie is ready
                      </span>
                    </div>
                    {suggestions && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-white/5 px-2.5 py-1 text-[11px] text-slate-400">
                        <Clock className="h-3 w-3" /> {suggestions.meal_context.ist_time}
                      </span>
                    )}
                  </div>

                  <p className="text-sm text-slate-300 leading-relaxed">
                    Order in <strong className="text-white">English, Hinglish, or Voice</strong>.
                    Every MCP tool call is visible, your diet &amp; allergens are enforced in code,
                    and nothing gets placed until you preview and say <strong className="text-white">yes</strong>.
                  </p>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                    {(
                      suggestions?.quick_prompts || [
                        "Order something spicy under ₹300 that arrives in 30 minutes",
                        "Bhai kuch spicy veg bhej do under ₹300",
                      ]
                    ).map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => handleSend(prompt)}
                        className="rounded-xl border border-[#262B36] bg-[#0F1115] px-3.5 py-2.5 text-left text-xs text-slate-200 hover:border-[#FC8019]/70 hover:bg-[#FC8019]/5 transition-colors"
                      >
                        “{prompt}”
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "assistant" && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#FC8019]/15 text-[#FC8019]">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-[85%] space-y-2 ${
                      msg.role === "user" ? "items-end" : "items-start"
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
                          ? "bg-[#FC8019] text-black font-medium"
                          : "border border-[#262B36] bg-[#151922] text-slate-100"
                      }`}
                    >
                      {(msg.role === "assistant" ? plainReply(msg.content) : msg.content) || (
                        <span className="inline-flex items-center gap-2 text-xs text-slate-400">
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-[#FC8019]" />
                          Genie is checking Twiggy MCP tools...
                        </span>
                      )}
                    </div>

                    {msg.repeat_approval_id && msg === messages.at(-1) && (
                      <button type="button" disabled={sending || recording || transcribing}
                        className="mt-2 rounded-xl border border-slate-600 px-3 py-2 text-sm"
                        onClick={() => handleSend("Order again")}>Order again</button>
                    )}
                    {msg.approval && msg.approval === pending && (
                      <CheckoutCard approval={msg.approval} disabled={sending || recording || transcribing}
                        editing={editingAddress} onEditingChange={(edit) => setEditingId(edit ? msg.approval!.id : null)}
                        onAddress={(address) => handleSend("Review this delivery address", address)}
                        onReply={handleSend} onEdit={() => composer.current?.focus()} />
                    )}

                    {msg.role === "assistant" && msg.meta && (
                      <div className="flex items-center gap-3 px-1 text-[10px] font-mono text-slate-500">
                        <span className="inline-flex items-center gap-1 text-emerald-500/80">
                          <ShieldCheck className="h-3 w-3" /> Guardrails verified
                        </span>
                        <span>{msg.meta.tool_calls_count} MCP calls</span>
                        <span>{(msg.meta.latency_ms || 0) / 1000}s</span>
                      </div>
                    )}
                  </div>

                  {msg.role === "user" && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-white/10 text-slate-200">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* COMPOSER */}
          <div className="border-t border-[#262B36] bg-[#13161D] px-4 py-3 md:px-8">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="mx-auto flex max-w-3xl items-center gap-2"
            >
              <button
                type="button"
                onClick={() => setTtsEnabled((v) => !v)}
                className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                  ttsEnabled
                    ? "border-[#FC8019] bg-[#FC8019]/15 text-[#FC8019]"
                    : "border-[#262B36] bg-[#0F1115] text-slate-400 hover:border-[#FC8019]/70 hover:text-white"
                }`}
                title={ttsEnabled ? "Voice reply ON" : "Enable voice reply (TTS)"}
                aria-label={ttsEnabled ? "Disable voice reply" : "Enable voice reply"}
              >
                {ttsEnabled ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
              </button>

              <button
                type="button"
                onClick={handleToggleVoice}
                disabled={sending || transcribing || editingAddress || !token}
                className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                  recording
                    ? "border-rose-500 bg-rose-500/20 text-rose-300 animate-pulse"
                    : "border-[#262B36] bg-[#0F1115] text-slate-300 hover:border-[#FC8019]/70 hover:text-white"
                }`}
                title={recording ? "Stop & transcribe voice" : "Speak in English or Hinglish"}
              >
                {transcribing ? (
                  <Loader2 className="h-4 w-4 animate-spin text-[#FC8019]" />
                ) : recording ? (
                  <MicOff className="h-4 w-4" />
                ) : (
                  <Mic className="h-4 w-4" />
                )}
              </button>

              <input
                ref={composer}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending || editingAddress || !token}
                placeholder={
                  recording
                    ? "Listening... click mic to send"
                    : editingAddress ? "Use the address form above or cancel checkout"
                    : pending?.second_step ? `Confirm ₹${pending.preview.total_amount}, No, or describe a change`
                    : pending ? "Reply Yes, No, or describe a change" : "Ask Genie: 'spicy veg under ₹300 in 30 mins' or 'make it two'..."
                }
                className="min-w-0 h-11 flex-1 rounded-xl border border-[#262B36] bg-[#0F1115] px-4 text-sm text-white placeholder:text-slate-500 focus:border-[#FC8019] focus:outline-none disabled:opacity-50"
              />

              <button
                type="submit"
                disabled={sending || editingAddress || !input.trim() || !token}
                className="flex h-11 items-center gap-1.5 rounded-xl bg-[#FC8019] px-4 text-sm font-semibold text-black hover:bg-[#ff9033] disabled:opacity-40 transition-colors"
              >
                {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                <span className="hidden sm:inline">Send</span>
              </button>
            </form>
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
        className="lg:hidden flex items-center justify-between bg-[#FC8019] text-black px-5 py-3 text-sm font-semibold"
        onClick={() => setPanelOpen(open => !open)}>
        <span>{panelOpen ? "Back to chat" : "View cart & orders"}</span>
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
