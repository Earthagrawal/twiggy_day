"use client";

import { useEffect, useRef, useState } from "react";
import {
  Check, ChevronDown, Copy, Eye, EyeOff, KeyRound, LoaderCircle, LogOut, Plus, UserRound, X,
} from "lucide-react";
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
  { id: "nonveg", label: "Non-veg" },
];
const ALLERGENS = ["peanut", "dairy", "egg", "gluten", "shellfish", "soy", "tree_nut"];
const TABS = ["profile", "login", "signup"] as const;
type Tab = (typeof TABS)[number];

const field = "block min-w-0 text-[13px] font-semibold";
const input = "mt-1.5 block h-11 w-full min-w-0 rounded-xl border border-[#d9d4cb] bg-white px-3 text-base font-normal text-twiggy-ink placeholder:text-twiggy-muted focus:border-twiggy-orange focus:outline-none focus:ring-2 focus:ring-twiggy-peach sm:text-sm";

interface Props {
  open: boolean;
  onClose: () => void;
  onSignOut: () => void;
  token: string | null;
  user: UserProfile | null;
  onAuthSuccess: (token: string, user: UserProfile) => void;
}

export function AuthProfileModal(props: Props) {
  // Start with fresh fields when the profile arrives or the signed-in user changes.
  return props.open ? <ProfileDialog key={props.user?.id} {...props} /> : null;
}

function ProfileDialog({ onClose, token, user, onAuthSuccess, onSignOut }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [tab, setTab] = useState<Tab>(user ? "profile" : "login");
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
  const labels = { profile: "Profile", login: "Log in", signup: "Sign up" };
  const actions = { profile: user ? "Update profile" : "Continue as guest", login: "Log in", signup: "Create account" };

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);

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

  return (
    <dialog
      ref={dialog}
      aria-labelledby="profile-title"
      className="m-auto max-h-none w-[calc(100%-1.5rem)] max-w-lg overflow-hidden rounded-3xl bg-white p-0 text-sm text-twiggy-ink shadow-2xl backdrop:bg-twiggy-ink/40 backdrop:backdrop-blur-sm"
      onCancel={(event) => {
        event.preventDefault();
        if (!loading) onClose();
      }}
      onClick={(event) => {
        if (!loading && event.target === event.currentTarget) onClose();
      }}
    >
      <form
        noValidate
        className="flex max-h-[min(92dvh,calc(100dvh-1.5rem))] flex-col"
        onSubmit={(event) => {
          event.preventDefault();
          if (loading || document.activeElement?.hasAttribute("readonly")) return;
          if (tab === "login") void handleLogin();
          else if (tab === "signup") void handleSignup();
          else void handleSaveProfile();
        }}
      >
        <div className="shrink-0 border-b border-twiggy-line px-4 pt-3 sm:px-6 sm:pt-4">
          <div className="flex items-center gap-2.5">
            <span className="grid size-9 place-items-center rounded-full bg-twiggy-peach text-twiggy-orange">
              <UserRound size={19} aria-hidden />
            </span>
            <h2 id="profile-title" className="text-xl font-semibold tracking-tight">Your account</h2>
            <button
              type="button"
              aria-label="Close profile"
              disabled={loading}
              onClick={onClose}
              className="ml-auto grid size-11 place-items-center rounded-full text-twiggy-muted hover:bg-twiggy-cream hover:text-twiggy-ink"
            >
              <X size={20} aria-hidden />
            </button>
          </div>
          <div className="mt-1 flex gap-6" role="group" aria-label="Account options">
            {TABS.map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={tab === key}
                disabled={loading}
                onClick={() => {
                  if (tab === key) return;
                  setTab(key);
                  setError(null);
                  if (body.current) body.current.scrollTop = 0;
                }}
                className={`-mb-px min-h-11 border-b-2 font-semibold ${tab === key
                  ? "border-twiggy-orange text-twiggy-ink"
                  : "border-transparent text-twiggy-muted hover:text-twiggy-ink"}`}
              >
                {labels[key]}
              </button>
            ))}
          </div>
        </div>

        <div ref={body} className="min-h-0 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6 sm:py-5">
          <fieldset disabled={loading} className="min-w-0 space-y-4">
            {tab !== "profile" && (
              <div className={`grid gap-3 ${tab === "signup" ? "sm:grid-cols-2" : ""}`}>
                <label className={field}>
                  Email
                  <input type="email" required autoComplete="username" className={input}
                    value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
                </label>
                <label className={field}>
                  Password
                  <input type="password" required autoComplete={tab === "signup" ? "new-password" : "current-password"}
                    minLength={tab === "signup" ? 4 : undefined} className={input}
                    value={password} onChange={(e) => setPassword(e.target.value)}
                    placeholder={tab === "signup" ? "At least 4 characters" : "Enter your password"} />
                </label>
              </div>
            )}

            {tab !== "login" && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <label className={field}>
                    Name
                    <input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)}
                      placeholder="Your name" className={input} />
                  </label>
                  <label className={field}>
                    City
                    <span className="relative block">
                      <select className={`${input} appearance-none pl-2 pr-6 sm:pl-3 sm:pr-8`}
                        value={city} onChange={(e) => setCity(e.target.value)}>
                        {CITIES.map((c) => <option key={c}>{c}</option>)}
                      </select>
                      <ChevronDown className="pointer-events-none absolute right-1.5 top-3.5 text-twiggy-muted sm:right-3" size={16} aria-hidden />
                    </span>
                  </label>
                  <div className="col-span-2 grid grid-cols-[minmax(0,1fr)_5.5rem] gap-3 sm:grid-cols-[minmax(0,1fr)_7rem]">
                    <label className={field}>
                      Delivery address
                      <input autoComplete="street-address" className={input} placeholder="Street, locality"
                        value={address} onChange={(e) => setAddress(e.target.value)} />
                    </label>
                    <label className={field}>
                      Budget (₹)
                      <input type="number" required min={50} inputMode="numeric" className={input}
                        value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
                    </label>
                  </div>
                </div>
                <fieldset>
                  <legend className={field}>Diet</legend>
                  <div className="mt-1.5 grid grid-cols-2 gap-2 min-[430px]:grid-cols-4">
                    {DIETS.map((d) => (
                      <label key={d.id} className="cursor-pointer">
                        <input type="radio" name="diet" value={d.id} checked={diet === d.id}
                          onChange={() => setDiet(d.id)} className="peer sr-only" />
                        <span className="grid min-h-11 place-items-center rounded-xl border border-twiggy-line text-[13px] font-medium hover:bg-twiggy-cream peer-checked:border-twiggy-orange peer-checked:bg-twiggy-peach peer-checked:font-semibold peer-checked:text-[#ac3011] peer-focus-visible:ring-2 peer-focus-visible:ring-twiggy-ink">
                          {d.label}
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>
                <fieldset>
                  <legend className={field}>Allergens to exclude</legend>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    {ALLERGENS.map((a) => {
                      const selected = allergens.includes(a);
                      const Icon = selected ? Check : Plus;
                      return (
                        <label key={a} className="cursor-pointer">
                          <input type="checkbox" className="peer sr-only" checked={selected}
                            onChange={() => setAllergens((prev) => selected ? prev.filter((x) => x !== a) : [...prev, a])} />
                          <span className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-twiggy-line px-3 text-[13px] font-medium capitalize hover:bg-twiggy-cream peer-checked:border-twiggy-ink peer-checked:bg-twiggy-ink peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-twiggy-orange peer-focus-visible:ring-offset-1 [@media(pointer:coarse)]:min-h-11">
                            <Icon size={14} aria-hidden />{a.replaceAll("_", " ")}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </fieldset>
              </>
            )}
            {token && (
              <div className="border-t border-twiggy-line pt-2">
                <TokenOptions token={token} />
                <button type="button" onClick={onSignOut}
                  className="flex min-h-11 items-center gap-2 text-[13px] font-medium text-red-700 hover:underline">
                  <LogOut size={16} aria-hidden /> Sign out on this device
                </button>
              </div>
            )}
          </fieldset>
        </div>

        <div className="shrink-0 border-t border-twiggy-line bg-white px-4 py-3 sm:px-6 sm:py-4">
          {error && (
            <p role="alert" className="mb-3 max-h-[15dvh] overflow-auto rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-800 [overflow-wrap:anywhere]">
              {error}
            </p>
          )}
          <div className="flex gap-2">
            <button type="submit" disabled={loading}
              className="flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl bg-twiggy-orange px-2 font-semibold text-white hover:bg-[#c93816] disabled:opacity-60">
              {loading && <LoaderCircle size={16} className="animate-spin" aria-hidden />}
              {actions[tab]}
            </button>
            {tab === "profile" && (
              <button type="button" disabled={loading} onClick={handleFreshEvalUser}
                title="Create a fresh guest profile with its own cart and order history"
                className="min-h-11 rounded-xl border border-twiggy-line px-3 text-[13px] font-semibold hover:bg-twiggy-cream">
                New Eval Token
              </button>
            )}
          </div>
        </div>
      </form>
    </dialog>
  );
}

function TokenOptions({ token }: { token: string }) {
  const [visible, setVisible] = useState(false);
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (copy !== "copied") return;
    const timer = setTimeout(() => setCopy("idle"), 1800);
    return () => clearTimeout(timer);
  }, [copy]);

  async function copyToken() {
    try {
      await navigator.clipboard.writeText(token);
      setCopy("copied");
    } catch {
      setCopy("failed");
    }
  }

  return (
    <div className="space-y-2 rounded-xl bg-twiggy-cream p-3 text-[13px]">
      <p className="flex items-center gap-2 font-semibold"><KeyRound size={16} aria-hidden /> MCP bearer token</p>
      <div className="flex items-center gap-2">
        <input readOnly aria-label="MCP bearer token" autoComplete="off"
          value={visible ? token : "••••••••"} onFocus={(event) => event.target.select()}
          className="h-11 min-w-0 flex-1 rounded-lg border border-twiggy-line bg-white px-2 font-mono text-base sm:text-xs" />
        <button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? "Hide token" : "Show token"}
          className="grid size-11 place-items-center rounded-lg hover:bg-white">
          {visible ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
        </button>
        <button type="button" onClick={copyToken} aria-label="Copy token"
          className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg px-2 font-semibold hover:bg-white">
          {copy === "copied" ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
          <span className="sr-only sm:not-sr-only" aria-live="polite">{copy === "copied" ? "Copied" : "Copy"}</span>
        </button>
      </div>
      {copy === "failed" && <p role="alert">Show the token, then select and copy it manually.</p>}
      <p className="text-xs text-twiggy-muted">Keep this token private. A new token starts a separate cart and order history.</p>
    </div>
  );
}
