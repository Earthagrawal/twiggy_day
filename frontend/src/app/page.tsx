"use client";

import { useEffect, useRef, useState } from "react";
import {
  Bot,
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
  utter.rate = 1.04;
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
  const [activeOrder, setActiveOrder] = useState<OrderSnapshot | null>(null);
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

  const hydrateUserData = async (tok: string) => {
    const [prof, crt, ords, sugg] = await Promise.all([
      fetchProfile(tok),
      fetchCart(tok),
      fetchOrders(tok),
      fetchSuggestions(tok),
    ]);
    setUser(prof);
    setCart(crt);
    setOrders(ords);
    setSuggestions(sugg);
    if (ords.length > 0 && ords[0].status !== "DELIVERED" && ords[0].status !== "CANCELLED") {
      setActiveOrder(ords[0]);
    }
  };

  // Boot: restore token or auto-provision a fresh guest profile via /api/eval/token
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const saved = typeof window !== "undefined" ? localStorage.getItem(TOKEN_STORAGE_KEY) : null;
        if (saved) {
          try {
            await hydrateUserData(saved);
            if (!cancelled) setToken(saved);
            return;
          } catch {
            localStorage.removeItem(TOKEN_STORAGE_KEY);
          }
        }
        const created = await createEvalSession({
          name: "Genie Guest",
          city: "Bengaluru",
          address: "Indiranagar, Bengaluru",
          diet: "veg",
          allergens: ["peanut"],
          budget: 500,
        });
        if (cancelled) return;
        localStorage.setItem(TOKEN_STORAGE_KEY, created.token);
        setToken(created.token);
        await hydrateUserData(created.token);
      } catch (e: any) {
        if (!cancelled) {
          setBootError(e.message || "Could not connect to Twiggy backend on port 8000.");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Auto-scroll chat feed
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // G3: Live SSE subscription for active order status updates
  useEffect(() => {
    if (!token || !activeOrder) return;
    if (activeOrder.status === "DELIVERED" || activeOrder.status === "CANCELLED") return;

    const controller = new AbortController();
    subscribeOrderStream(
      token,
      activeOrder.order_id,
      (updated) => {
        setActiveOrder(updated);
        setOrders((prev) => [updated, ...prev.filter((o) => o.order_id !== updated.order_id)]);
      },
      controller.signal
    ).catch(() => {});

    return () => controller.abort();
  }, [token, activeOrder?.order_id]);

  const handleAuthSuccess = async (newToken: string, newUser: UserProfile) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    if (newUser.id !== user?.id) {
      // Boot the new account in a fresh document, isolated from old streams and state.
      window.location.reload();
      return;
    }
    setToken(newToken);
    setUser(newUser);
    setSessionId(null);
    setMessages([]);
    setActiveOrder(null);
    await hydrateUserData(newToken);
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
          setActiveOrder(ord);
          setOrders((prev) => [ord, ...prev.filter((o) => o.order_id !== ord.order_id)]);
        },
        onDone: (meta) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? {
                    ...m,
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
        onError: (err) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstMsgId
                ? { ...m, content: m.content || `Error: ${err}` }
                : m
            )
          );
        },
      }, undefined, pending?.id ?? (/^order again$/i.test(text) ? messages.at(-1)?.repeat_approval_id ?? undefined : undefined), checkoutAddress);
    } catch {
      setMessages((prev) => prev.map((m) => m.id === asstMsgId
        ? { ...m, content: "Connection lost. Check your cart and orders before retrying." }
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
    if (!token) return;
    try {
      const updated = await cancelOrderApi(token, orderId);
      setActiveOrder(updated);
      setOrders((prev) => prev.map((o) => (o.order_id === orderId ? updated : o)));
    } catch (e: any) {
      alert(e.message || "Could not cancel order.");
    }
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#0F1115]">
      {/* HEADER BAR */}
      <header className="flex items-center justify-between border-b border-[#262B36] bg-[#13161D] px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#FC8019] to-amber-500 text-black font-black shadow-lg shadow-[#FC8019]/20">
            TG
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-white">Twiggy Genie</h1>
              <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                MCP Live
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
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
            onClick={() => setTtsEnabled((v) => !v)}
            className={`rounded-xl border p-2 transition-colors ${
              ttsEnabled
                ? "border-[#FC8019] bg-[#FC8019]/15 text-[#FC8019]"
                : "border-[#262B36] bg-[#0F1115] text-slate-400 hover:text-white"
            }`}
            title={ttsEnabled ? "Voice reply ON" : "Enable voice reply (TTS)"}
          >
            {ttsEnabled ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
          </button>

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
            Profile &amp; Token
          </button>
        </div>
      </header>

      {bootError && (
        <div className="bg-rose-950/70 border-b border-rose-500/40 px-5 py-2 text-xs text-rose-200">
          {bootError}
        </div>
      )}

      {/* MAIN TWO-COLUMN WORKSPACE */}
      <div className="grid flex-1 min-h-0 grid-cols-1 lg:grid-cols-[1fr_340px]">
        {/* LEFT: STREAMING GENIE CHAT */}
        <main className="flex min-h-0 flex-col">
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
                      {msg.content || (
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
                className="h-11 flex-1 rounded-xl border border-[#262B36] bg-[#0F1115] px-4 text-sm text-white placeholder:text-slate-500 focus:border-[#FC8019] focus:outline-none disabled:opacity-50"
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
        <div className="hidden lg:block min-h-0">
          <CartAndOrdersPanel
            cart={cart}
            activeOrder={activeOrder}
            orders={orders}
            onChangeQty={handleCartQty}
            onCancelOrder={handleCancelOrder}
            onQuickPrompt={(txt) => handleSend(txt)}
          />
        </div>
      </div>

      <AuthProfileModal
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        token={token}
        user={user}
        onAuthSuccess={handleAuthSuccess}
      />
    </div>
  );
}
