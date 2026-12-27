"use client";

import { useState } from "react";
import { Check, Copy, KeyRound, ShieldCheck, User as UserIcon, X } from "lucide-react";
import {
  createEvalSession,
  loginUser,
  signupUser,
  updateProfile,
  type UserProfile,
} from "@/lib/api";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = [
  { id: "veg", label: "Veg" },
  { id: "jain", label: "Jain" },
  { id: "eggetarian", label: "Eggetarian" },
  { id: "nonveg", label: "Non-Veg" },
];
const ALLERGENS = ["peanut", "dairy", "egg", "gluten", "shellfish", "soy", "tree_nut"];

interface Props {
  open: boolean;
  onClose: () => void;
  onSignOut: () => void;
  token: string | null;
  user: UserProfile | null;
  onAuthSuccess: (token: string, user: UserProfile) => void;
}

export function AuthProfileModal({ open, onClose, token, user, onAuthSuccess, onSignOut }: Props) {
  const [tab, setTab] = useState<"profile" | "login" | "signup">(user ? "profile" : "login");
  const [name, setName] = useState(user?.name || "Earth");
  const [email, setEmail] = useState(user?.email?.includes("@twiggy.eval") ? "" : user?.email || "");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState(user?.city || "Bengaluru");
  const [address, setAddress] = useState(user?.address || "Indiranagar, Bengaluru");
  const [diet, setDiet] = useState(user?.diet || "veg");
  const [allergens, setAllergens] = useState<string[]>(user?.allergens || ["peanut"]);
  const [budget, setBudget] = useState(user?.budget || 500);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSaveProfile = async () => {
    setLoading(true);
    setError(null);
    try {
      if (token && user) {
        const updated = await updateProfile(token, {
          name,
          city,
          address,
          diet,
          allergens,
          budget: Number(budget) || 500,
        });
        onAuthSuccess(token, updated);
      } else {
        const res = await createEvalSession({
          name,
          city,
          address,
          diet,
          allergens,
          budget: Number(budget) || 500,
        });
        onAuthSuccess(res.token, res.profile);
      }
      onClose();
    } catch (e: any) {
      setError(e.message || "Failed to save profile");
    } finally {
      setLoading(false);
    }
  };

  const handleFreshEvalUser = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await createEvalSession({
        name: name || `Eval (${city})`,
        city,
        address: address || `Central ${city}`,
        diet,
        allergens,
        budget: Number(budget) || 500,
      });
      onAuthSuccess(res.token, res.profile);
      onClose();
    } catch (e: any) {
      setError(e.message || "Failed to create fresh eval user");
    } finally {
      setLoading(false);
    }
  };

  const handleLogin = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await loginUser({ email, password });
      onAuthSuccess(res.token, res.user);
      onClose();
    } catch (e: any) {
      setError(e.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const handleSignup = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await signupUser({
        email,
        password,
        name,
        city,
        address,
        diet,
        allergens,
        budget: Number(budget) || 500,
      });
      onAuthSuccess(res.token, res.user);
      onClose();
    } catch (e: any) {
      setError(e.message || "Signup failed");
    } finally {
      setLoading(false);
    }
  };

  const copyToken = async () => {
    if (!token) return;
    await navigator.clipboard.writeText(token);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="w-full max-w-lg rounded-2xl border border-[#262B36] bg-[#151820] shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#262B36] px-5 py-4">
          <div className="flex items-center gap-2">
            <UserIcon className="h-5 w-5 text-[#FC8019]" />
            <h2 className="text-base font-semibold text-white">Profile, Guardrails & MCP Auth</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-white/5 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex border-b border-[#262B36] px-5 pt-2 gap-4 text-sm">
          {(["profile", "login", "signup"] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => {
                setTab(t);
                setError(null);
              }}
              className={`pb-2.5 capitalize font-medium border-b-2 transition-colors ${
                tab === t
                  ? "border-[#FC8019] text-white"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {t === "profile" ? "Dietary Profile" : t === "login" ? "Log In" : "Sign Up"}
            </button>
          ))}
        </div>

        <div className="p-5 space-y-4 max-h-[72vh] overflow-y-auto">
          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
              {error}
            </div>
          )}

          {tab === "login" && (
            <div className="space-y-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Email</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                />
              </div>
              <button
                type="button"
                disabled={loading}
                onClick={handleLogin}
                className="w-full rounded-xl bg-[#FC8019] py-2.5 text-sm font-semibold text-black hover:bg-[#ff9033] disabled:opacity-50"
              >
                {loading ? "Logging in..." : "Log In"}
              </button>
            </div>
          )}

          {(tab === "profile" || tab === "signup") && (
            <div className="space-y-3.5">
              {tab === "signup" && (
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">Email</label>
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">Password</label>
                    <input
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="min 4 chars"
                      className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                    />
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Name</label>
                  <input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">City</label>
                  <select
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                  >
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="block text-xs text-slate-400 mb-1">Delivery Address</label>
                  <input
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Budget (₹)</label>
                  <input
                    type="number"
                    min={50}
                    value={budget}
                    onChange={(e) => setBudget(Number(e.target.value))}
                    className="w-full rounded-xl border border-[#262B36] bg-[#0F1115] px-3 py-2 text-sm text-white focus:border-[#FC8019] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs text-slate-400 mb-1.5">
                  Diet (Code-Enforced Guardrail)
                </label>
                <div className="grid grid-cols-4 gap-2">
                  {DIETS.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setDiet(d.id)}
                      className={`rounded-xl border px-2.5 py-2 text-xs font-medium transition-colors ${
                        diet === d.id
                          ? "border-[#FC8019] bg-[#FC8019]/15 text-[#FC8019]"
                          : "border-[#262B36] bg-[#0F1115] text-slate-300 hover:border-slate-500"
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs text-slate-400 mb-1.5">
                  Allergens to Block (Hard Code-Level Filter)
                </label>
                <div className="flex flex-wrap gap-2">
                  {ALLERGENS.map((a) => {
                    const active = allergens.includes(a);
                    return (
                      <button
                        key={a}
                        type="button"
                        onClick={() => toggleAllergen(a)}
                        className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                          active
                            ? "border-rose-500/70 bg-rose-500/20 text-rose-200"
                            : "border-[#262B36] bg-[#0F1115] text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {active ? `✕ ${a}` : `+ ${a}`}
                      </button>
                    );
                  })}
                </div>
              </div>

              {tab === "profile" ? (
                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    disabled={loading}
                    onClick={handleSaveProfile}
                    className="flex-1 rounded-xl bg-[#FC8019] py-2.5 text-sm font-semibold text-black hover:bg-[#ff9033] disabled:opacity-50"
                  >
                    {loading ? "Saving..." : "Update Profile"}
                  </button>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={handleFreshEvalUser}
                    className="rounded-xl border border-[#262B36] bg-[#0F1115] px-3.5 py-2.5 text-xs font-medium text-slate-200 hover:border-[#FC8019]/60"
                    title="Creates a fresh isolated user via POST /api/eval/token"
                  >
                    New Eval Token
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={loading}
                  onClick={handleSignup}
                  className="w-full rounded-xl bg-[#FC8019] py-2.5 text-sm font-semibold text-black hover:bg-[#ff9033] disabled:opacity-50"
                >
                  {loading ? "Creating Account..." : "Create Account"}
                </button>
              )}
            </div>
          )}

          {token && (
            <div className="rounded-xl border border-[#262B36] bg-[#0F1115] p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <KeyRound className="h-3.5 w-3.5 text-[#FC8019]" />
                  MCP Bearer Token (for Claude / Cursor / Inspector)
                </span>
                <button
                  type="button"
                  onClick={copyToken}
                  className="inline-flex items-center gap-1 rounded-lg bg-white/5 px-2 py-1 text-[11px] text-slate-200 hover:bg-white/10"
                >
                  {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
              <div className="truncate font-mono text-[11px] text-slate-400">{token}</div>
              <button type="button" className="mt-2 text-xs text-rose-300 underline" onClick={onSignOut}>
                Sign out on this device
              </button>
              <div className="flex items-center gap-1 text-[11px] text-emerald-400/90">
                <ShieldCheck className="h-3 w-3" />
                Every /mcp call isolates cart & orders strictly to this user.
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
