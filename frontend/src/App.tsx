import React, { useEffect, useRef, useState } from 'react'
import {
  Sparkles,
  Plus,
  Send,
  ShoppingBag,
  Trash2,
  Minus,
  Clock,
  CheckCircle2,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Wrench,
  LogOut,
  Compass,
  Menu,
  X,
  MessageSquare,
  Loader2,
  MapPin,
  ShieldCheck,
  PackageCheck,
} from 'lucide-react'
import { api, ApiError } from './api'
import { AuthPanel } from './components/AuthPanel'
import { ExploreModal } from './components/ExploreModal'
import { VoiceControls } from './components/VoiceControls'
import { appendTranscript, orderStatusNotice } from './experience'
import type {
  Cart,
  ChatMessage,
  ChatSessionSummary,
  DietType,
  Order,
  OrderPreview,
  ToolCallTrace,
  User,
} from './types'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const DIETS: DietType[] = ['veg', 'jain', 'eggetarian', 'nonveg']
const ALLERGENS = ['peanut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish', 'tree_nut']
const ORDER_STEPS: Order['status'][] = [
  'PLACED',
  'ACCEPTED',
  'PREPARING',
  'OUT_FOR_DELIVERY',
  'DELIVERED',
]

const EXAMPLE_PROMPTS = [
  "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian.",
  'Get me a light jain lunch',
  'Chicken biryani for two',
  'Swap paneer for something less spicy',
]

function renderFormattedText(text: string) {
  const lines = text.split('\n')
  return (
    <div className="space-y-1.5 text-sm leading-relaxed">
      {lines.map((line, idx) => {
        if (!line.trim()) return <div key={idx} className="h-1" />
        const parts = line.split(/(\*\*[^*]+\*\*)/g)
        return (
          <p key={idx} className={line.startsWith('- ') ? 'pl-2' : ''}>
            {parts.map((part, i) =>
              part.startsWith('**') && part.endsWith('**') ? (
                <strong key={i} className="font-semibold text-slate-900">
                  {part.slice(2, -2)}
                </strong>
              ) : (
                <span key={i}>{part}</span>
              )
            )}
          </p>
        )
      })}
    </div>
  )
}

export default function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('twiggy_token'))
  const [user, setUser] = useState<User | null>(null)
  const [authLoading, setAuthLoading] = useState<boolean>(!!localStorage.getItem('twiggy_token'))

  const [sessions, setSessions] = useState<ChatSessionSummary[]>([])
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [liveTools, setLiveTools] = useState<ToolCallTrace[]>([])
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({})
  const [pendingConfirmationId, setPendingConfirmationId] = useState<string | null>(null)

  const [cart, setCart] = useState<Cart | null>(null)
  const [preview, setPreview] = useState<OrderPreview | null>(null)
  const [activeOrder, setActiveOrder] = useState<Order | null>(null)
  const [orderNotice, setOrderNotice] = useState<string | null>(null)
  const [orders, setOrders] = useState<Order[]>([])
  const [rightTab, setRightTab] = useState<'cart' | 'orders'>('cart')

  const [savingProfile, setSavingProfile] = useState(false)
  const [cartBusy, setCartBusy] = useState(false)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)
  const [showExplore, setShowExplore] = useState(false)
  const [mobilePanel, setMobilePanel] = useState<'chat' | 'sidebar' | 'cart'>('chat')

  const chatEndRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending, liveTools])

  const loadWorkspaceData = async (tok: string) => {
    const [me, cartRes, sessionsRes, ordersRes] = await Promise.all([
      api.getMe(tok),
      api.getCart(tok),
      api.listSessions(tok),
      api.listOrders(tok),
    ])
    setUser(me)
    setCart(cartRes)
    setSessions(sessionsRes.sessions)
    setOrders(ordersRes.orders)
    if (ordersRes.orders.length > 0) {
      setActiveOrder(ordersRes.orders[0])
    }
    if (sessionsRes.sessions.length > 0) {
      const firstId = sessionsRes.sessions[0].id
      setActiveSessionId(firstId)
      const detail = await api.getSession(tok, firstId)
      setMessages(detail.messages)
    }
  }

  useEffect(() => {
    if (!token) {
      setAuthLoading(false)
      return
    }
    loadWorkspaceData(token)
      .catch(() => {
        localStorage.removeItem('twiggy_token')
        setToken(null)
        setUser(null)
      })
      .finally(() => setAuthLoading(false))
  }, [token])

  // Poll active order status every 5 seconds so simulator progress is visible live
  useEffect(() => {
    if (!token || !activeOrder) return
    if (activeOrder.status === 'DELIVERED' || activeOrder.status === 'CANCELLED') return
    const timer = setInterval(async () => {
      try {
        const updated = await api.trackOrder(token, activeOrder.id)
        const notice = orderStatusNotice(activeOrder, updated)
        if (notice) setOrderNotice(notice)
        setActiveOrder(updated)
        setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)))
      } catch {
        // ignore polling error
      }
    }, 5000)
    return () => clearInterval(timer)
  }, [token, activeOrder?.id, activeOrder?.status])

  const handleAuthenticated = (newToken: string, authedUser: User) => {
    localStorage.setItem('twiggy_token', newToken)
    setToken(newToken)
    setUser(authedUser)
    setMessages([])
    setActiveSessionId(null)
    setPendingConfirmationId(null)
  }

  const handleLogout = () => {
    localStorage.removeItem('twiggy_token')
    setToken(null)
    setUser(null)
    setMessages([])
    setCart(null)
    setOrders([])
    setActiveOrder(null)
    setOrderNotice(null)
    setSessions([])
  }

  const handleNewChat = async () => {
    setActiveSessionId(null)
    setMessages([])
    setPendingConfirmationId(null)
    setPreview(null)
    setMobilePanel('chat')
  }

  const handleSelectSession = async (id: string) => {
    if (!token) return
    try {
      const detail = await api.getSession(token, id)
      setActiveSessionId(id)
      setMessages(detail.messages)
      setPendingConfirmationId(null)
      setMobilePanel('chat')
    } catch (e) {
      setErrorBanner(e instanceof ApiError ? e.message : 'Failed to load conversation')
    }
  }

  const handleDeleteSession = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation()
    if (!token) return
    await api.deleteSession(token, id)
    setSessions((prev) => prev.filter((s) => s.id !== id))
    if (activeSessionId === id) {
      setActiveSessionId(null)
      setMessages([])
    }
  }

  const handleUpdateProfile = async (
    patch: Partial<Pick<User, 'diet' | 'allergens' | 'city' | 'budget'>>
  ) => {
    if (!token || !user) return
    setSavingProfile(true)
    setErrorBanner(null)
    try {
      const updated = await api.updateProfile(token, patch)
      setUser(updated)
    } catch (e) {
      setErrorBanner(e instanceof ApiError ? e.message : 'Failed to update profile')
    } finally {
      setSavingProfile(false)
    }
  }

  const toggleAllergen = (a: string) => {
    if (!user) return
    const next = user.allergens.includes(a)
      ? user.allergens.filter((x) => x !== a)
      : [...user.allergens, a]
    handleUpdateProfile({ allergens: next })
  }

  const sendMessage = async (textToSend?: string) => {
    const content = (textToSend ?? input).trim()
    if (!content || !token || sending) return

    setErrorBanner(null)
    if (!textToSend) setInput('')
    setSending(true)
    setLiveTools([])
    setPreview(null)

    const tempUserId = `u-${Date.now()}`
    const tempAssistantId = `a-${Date.now()}`
    setMessages((prev) => [
      ...prev,
      { id: tempUserId, role: 'user', content },
      { id: tempAssistantId, role: 'assistant', content: '', tool_calls: [] },
    ])

    try {
      let streamedText = ''
      const streamedTools: ToolCallTrace[] = []
      const res = await api.streamChat(
        token,
        { session_id: activeSessionId, message: content },
        {
          onToolCall: (tc) => {
            streamedTools.push(tc)
            setLiveTools([...streamedTools])
          },
          onDelta: (chunk) => {
            streamedText += chunk
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? { ...m, content: streamedText, tool_calls: [...streamedTools] }
                  : m
              )
            )
          },
        }
      )

      setActiveSessionId(res.session_id)
      setCart(res.cart)
      setPendingConfirmationId(res.pending_confirmation_id ?? null)
      setMessages((prev) =>
        prev.map((m) =>
          m.id === tempAssistantId
            ? { ...m, content: res.reply, tool_calls: res.tool_calls }
            : m
        )
      )

      const sessionsRes = await api.listSessions(token)
      setSessions(sessionsRes.sessions)

      if (res.last_order_id) {
        const ord = await api.trackOrder(token, res.last_order_id)
        setActiveOrder(ord)
        const ordersRes = await api.listOrders(token)
        setOrders(ordersRes.orders)
        setRightTab('orders')
      }
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : 'Failed to communicate with Genie'
      setErrorBanner(msg)
      setMessages((prev) => prev.filter((m) => m.id !== tempAssistantId))
    } finally {
      setSending(false)
      setLiveTools([])
    }
  }

  const handleQtyChange = async (itemId: number, newQty: number) => {
    if (!token) return
    setCartBusy(true)
    setErrorBanner(null)
    setPreview(null)
    try {
      const updated = await api.updateCartItem(token, itemId, newQty)
      setCart(updated)
    } catch (e) {
      setErrorBanner(e instanceof ApiError ? e.message : 'Failed to update cart')
    } finally {
      setCartBusy(false)
    }
  }

  const handlePreviewOrder = async (highValueApproved = false, budgetOverride = false) => {
    if (!token) return
    setCartBusy(true)
    setErrorBanner(null)
    try {
      const res = await api.previewOrder(token, {
        high_value_approved: highValueApproved,
        budget_override_approved: budgetOverride,
      })
      setPreview(res)
      setPendingConfirmationId(res.confirmation_id)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'HIGH_VALUE_APPROVAL_REQUIRED') {
        const approved = window.confirm(
          `${e.message}\n\nClick OK to explicitly approve this order above ₹2,000.`
        )
        if (approved) {
          await handlePreviewOrder(true, true)
        }
      } else if (e instanceof ApiError && e.code === 'BUDGET_EXCEEDED') {
        const approved = window.confirm(
          `${e.message}\n\nClick OK to override your default budget for this order.`
        )
        if (approved) {
          await handlePreviewOrder(highValueApproved, true)
        }
      } else {
        setErrorBanner(e instanceof ApiError ? e.message : 'Failed to preview order')
      }
    } finally {
      setCartBusy(false)
    }
  }

  const handlePlaceOrderFromPreview = async () => {
    if (!token || !preview) return
    setCartBusy(true)
    setErrorBanner(null)
    try {
      const order = await api.placeOrder(token, {
        confirmation_id: preview.confirmation_id,
        high_value_approved: preview.total > 2000,
        budget_override_approved: true,
      })
      setActiveOrder(order)
      setOrders((prev) => [order, ...prev])
      setPreview(null)
      setPendingConfirmationId(null)
      setCart(await api.getCart(token))
      setRightTab('orders')
    } catch (e) {
      setErrorBanner(e instanceof ApiError ? e.message : 'Failed to place order')
    } finally {
      setCartBusy(false)
    }
  }

  const handleCancelOrder = async (orderId: string) => {
    if (!token) return
    setCartBusy(true)
    setErrorBanner(null)
    try {
      const updated = await api.cancelOrder(token, orderId)
      setActiveOrder(updated)
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)))
    } catch (e) {
      setErrorBanner(e instanceof ApiError ? e.message : 'Failed to cancel order')
    } finally {
      setCartBusy(false)
    }
  }

  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-surface-cream">
        <Loader2 className="w-7 h-7 animate-spin text-brand-500" />
      </div>
    )
  }

  if (!token || !user) {
    return <AuthPanel onAuthenticated={handleAuthenticated} />
  }

  return (
    <div className="h-screen flex flex-col bg-surface-cream overflow-hidden">
      {/* Top mobile header */}
      <header className="lg:hidden bg-white border-b border-orange-100 px-4 py-2.5 flex items-center justify-between">
        <button
          type="button"
          onClick={() => setMobilePanel(mobilePanel === 'sidebar' ? 'chat' : 'sidebar')}
          className="p-2 rounded-xl hover:bg-surface-sand"
        >
          {mobilePanel === 'sidebar' ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
        <div className="flex items-center gap-2 font-bold text-slate-900">
          <span className="w-7 h-7 rounded-xl bg-brand-500 text-white flex items-center justify-center">
            <Sparkles className="w-4 h-4" />
          </span>
          Twiggy Genie
        </div>
        <button
          type="button"
          onClick={() => setMobilePanel(mobilePanel === 'cart' ? 'chat' : 'cart')}
          className="relative p-2 rounded-xl hover:bg-surface-sand"
        >
          <ShoppingBag className="w-5 h-5 text-slate-700" />
          {(cart?.item_count || 0) > 0 && (
            <span className="absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full bg-brand-500 text-white text-[10px] font-bold flex items-center justify-center">
              {cart?.item_count}
            </span>
          )}
        </button>
      </header>

      <div className="flex-1 flex min-h-0 relative">
        {/* LEFT SIDEBAR */}
        <aside
          className={`${
            mobilePanel === 'sidebar' ? 'flex absolute inset-0 z-30' : 'hidden'
          } lg:flex lg:static w-full lg:w-72 xl:w-80 bg-white border-r border-orange-100/80 flex-col shrink-0`}
        >
          <div className="p-4 border-b border-slate-100 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-2xl bg-gradient-to-br from-brand-500 to-amber-500 text-white flex items-center justify-center shadow-sm shadow-brand-500/30">
                <Sparkles className="w-5 h-5" />
              </div>
              <div>
                <div className="font-extrabold text-slate-900 leading-tight">Twiggy Genie</div>
                <div className="text-[11px] text-slate-500">AI Food Ordering MCP</div>
              </div>
            </div>
            <button
              type="button"
              onClick={handleNewChat}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-brand-50 text-brand-700 hover:bg-brand-100 text-xs font-semibold transition"
            >
              <Plus className="w-3.5 h-3.5" />
              New Chat
            </button>
          </div>

          {/* Recent Conversations */}
          <div className="px-4 pt-3 pb-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">
              Recent Conversations
            </div>
            <div className="space-y-1 max-h-40 overflow-y-auto pr-1">
              {sessions.length === 0 ? (
                <div className="text-xs text-slate-400 py-2">No previous chats yet.</div>
              ) : (
                sessions.map((s) => (
                  <div
                    key={s.id}
                    onClick={() => handleSelectSession(s.id)}
                    className={`group flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs cursor-pointer transition ${
                      activeSessionId === s.id
                        ? 'bg-brand-50 text-brand-700 font-semibold'
                        : 'text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-70" />
                      <span className="truncate">{s.title}</span>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => handleDeleteSession(s.id, e)}
                      className="opacity-0 group-hover:opacity-100 text-slate-400 hover:text-rose-600 p-0.5"
                      title="Delete chat"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* User Profile & Preferences */}
          <div className="flex-1 overflow-y-auto px-4 py-3 border-t border-slate-100 space-y-4">
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Profile & Guardrails
                </span>
                {savingProfile && <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-500" />}
              </div>
              <div className="p-3 rounded-2xl bg-surface-cream border border-orange-100/70 space-y-2.5">
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-sm font-bold text-slate-900">{user.name}</div>
                    <div className="text-[11px] text-slate-500 truncate max-w-[160px]">{user.email}</div>
                  </div>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-white"
                    title="Sign out"
                  >
                    <LogOut className="w-4 h-4" />
                  </button>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10px] font-semibold text-slate-500 mb-1">
                      City
                    </label>
                    <select
                      value={user.city}
                      onChange={(e) => handleUpdateProfile({ city: e.target.value })}
                      className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[10px] font-semibold text-slate-500 mb-1">
                      Budget (₹)
                    </label>
                    <input
                      type="number"
                      min={50}
                      max={20000}
                      value={user.budget}
                      onChange={(e) =>
                        handleUpdateProfile({ budget: Math.max(50, Number(e.target.value) || 500) })
                      }
                      className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">
                Diet Preference
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {DIETS.map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => handleUpdateProfile({ diet: d })}
                    className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold border capitalize transition ${
                      user.diet === d
                        ? 'bg-brand-500 border-brand-500 text-white shadow-sm'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">
                Allergen Exclusions
              </div>
              <div className="flex flex-wrap gap-1.5">
                {ALLERGENS.map((a) => {
                  const active = user.allergens.includes(a)
                  return (
                    <button
                      key={a}
                      type="button"
                      onClick={() => toggleAllergen(a)}
                      className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition ${
                        active
                          ? 'bg-rose-50 border-rose-400 text-rose-700'
                          : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {active ? `✕ ${a}` : a}
                    </button>
                  )
                })}
              </div>
            </div>

            <button
              type="button"
              onClick={() => setShowExplore(true)}
              className="w-full inline-flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl border border-orange-200 bg-brand-50/60 hover:bg-brand-50 text-brand-700 text-xs font-bold transition"
            >
              <Compass className="w-4 h-4" />
              Browse {user.city} Restaurants
            </button>
          </div>
        </aside>

        {/* MAIN CHAT */}
        <main
          className={`${
            mobilePanel === 'chat' ? 'flex' : 'hidden'
          } lg:flex flex-1 flex-col min-w-0 bg-surface-cream`}
        >
          {/* Status bar */}
          <div className="hidden lg:flex items-center justify-between px-6 py-3 bg-white/80 backdrop-blur border-b border-orange-100/80">
            <div className="flex items-center gap-3 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 font-semibold">
                <ShieldCheck className="w-3.5 h-3.5" />
                {user.diet.toUpperCase()}
              </span>
              <span className="inline-flex items-center gap-1">
                <MapPin className="w-3.5 h-3.5 text-brand-500" />
                {user.city}
              </span>
              <span>Budget: ₹{user.budget}</span>
              {user.allergens.length > 0 && (
                <span className="text-rose-600 font-medium">
                  No: {user.allergens.join(', ')}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() => setShowExplore(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700"
            >
              <Compass className="w-3.5 h-3.5 text-brand-500" />
              Explore Menu
            </button>
          </div>

          {errorBanner && (
            <div className="mx-4 lg:mx-6 mt-3 rounded-2xl bg-red-50 border border-red-200 px-4 py-2.5 text-xs text-red-700 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{errorBanner}</span>
              </div>
              <button
                type="button"
                onClick={() => setErrorBanner(null)}
                className="text-red-500 hover:text-red-700"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-4 lg:px-8 py-6 space-y-5">
            {messages.length === 0 ? (
              <div className="max-w-2xl mx-auto pt-8 text-center">
                <div className="w-14 h-14 mx-auto rounded-3xl bg-gradient-to-br from-brand-500 to-amber-500 text-white flex items-center justify-center shadow-lg shadow-brand-500/25 mb-4">
                  <Sparkles className="w-7 h-7" />
                </div>
                <h1 className="text-2xl font-extrabold text-slate-900">
                  Hi {user.name.split(' ')[0]}, what are we craving today?
                </h1>
                <p className="text-sm text-slate-500 mt-2 max-w-lg mx-auto">
                  Tell Genie your cravings, spice level, delivery time, or budget. Every MCP tool call is traced live and your diet & allergen guardrails are always enforced.
                </p>

                <div className="mt-7 grid sm:grid-cols-2 gap-2.5 text-left">
                  {EXAMPLE_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => sendMessage(prompt)}
                      className="p-3.5 rounded-2xl bg-white border border-orange-100 hover:border-brand-400 hover:shadow-sm transition text-xs font-medium text-slate-700 flex items-start gap-2.5"
                    >
                      <Sparkles className="w-4 h-4 text-brand-500 shrink-0 mt-0.5" />
                      <span>{prompt}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m) => {
                const isUser = m.role === 'user'
                const traceKey = String(m.id)
                const traceOpen = expandedTraces[traceKey] ?? true
                return (
                  <div
                    key={m.id}
                    className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
                  >
                    {!isUser && m.tool_calls && m.tool_calls.length > 0 && (
                      <div className="mb-1.5 max-w-2xl w-full">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedTraces((prev) => ({
                              ...prev,
                              [traceKey]: !traceOpen,
                            }))
                          }
                          className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-500 hover:text-slate-700 mb-1"
                        >
                          {traceOpen ? (
                            <ChevronDown className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5" />
                          )}
                          <Wrench className="w-3 h-3 text-brand-500" />
                          MCP Tool Trace ({m.tool_calls.length})
                        </button>
                        {traceOpen && (
                          <div className="flex flex-wrap gap-1.5">
                            {m.tool_calls.map((tc, idx) => (
                              <div
                                key={idx}
                                title={JSON.stringify(tc.args)}
                                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] border font-mono ${
                                  tc.ok
                                    ? 'bg-white border-emerald-200 text-slate-700'
                                    : 'bg-rose-50 border-rose-200 text-rose-700'
                                }`}
                              >
                                <span
                                  className={`w-1.5 h-1.5 rounded-full ${
                                    tc.ok ? 'bg-emerald-500' : 'bg-rose-500'
                                  }`}
                                />
                                <span className="font-semibold">{tc.tool}</span>
                                <span className="text-slate-400 font-sans">
                                  · {tc.summary} ({tc.duration_ms}ms)
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    <div
                      className={`max-w-2xl rounded-2xl px-4 py-3 shadow-sm ${
                        isUser
                          ? 'bg-brand-500 text-white rounded-br-md'
                          : 'bg-white border border-orange-100/80 text-slate-800 rounded-bl-md'
                      }`}
                    >
                      {isUser ? (
                        <p className="text-sm">{m.content}</p>
                      ) : m.content ? (
                        renderFormattedText(m.content)
                      ) : (
                        <div className="flex items-center gap-2 text-xs text-slate-500">
                          <Loader2 className="w-4 h-4 animate-spin text-brand-500" />
                          Genie is checking restaurants & guardrails...
                        </div>
                      )}
                    </div>
                  </div>
                )
              })
            )}
            {orderNotice && (
              <div role="status" className="max-w-2xl rounded-xl bg-amber-50 border border-amber-200 px-4 py-2 text-sm text-amber-900">
                {orderNotice}
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Pending confirmation quick action bar */}
          {pendingConfirmationId && !sending && (
            <div className="mx-4 lg:mx-8 mb-2 px-4 py-2.5 rounded-2xl bg-amber-50 border border-amber-200 flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-medium text-amber-900">
                Order preview ready (Confirmation ID active). Confirm to place your order:
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => sendMessage('Yes, confirm and place the order')}
                  className="px-3.5 py-1.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-bold transition shadow-sm"
                >
                  Confirm & Place Order
                </button>
              </div>
            </div>
          )}

          {/* Input composer */}
          <div className="p-4 lg:px-8 lg:pb-5 bg-white/70 backdrop-blur border-t border-orange-100/80">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                sendMessage()
              }}
              className="max-w-3xl mx-auto flex items-center gap-2 bg-white rounded-2xl border border-orange-200/80 p-1.5 shadow-sm focus-within:ring-2 focus-within:ring-brand-500/25 focus-within:border-brand-500"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending}
                placeholder="Ask Genie: e.g. Order something spicy under ₹300 in 30 mins..."
                className="flex-1 px-3.5 py-2 text-sm bg-transparent focus:outline-none text-slate-900 placeholder:text-slate-400"
              />
                <VoiceControls disabled={sending}
                  reply={[...messages].reverse().find((m) => m.role === 'assistant' && m.content)?.content ?? ''}
                  onTranscript={(text) => setInput((prev) => appendTranscript(prev, text))}
                />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-sm font-semibold disabled:opacity-50 transition"
              >
                {sending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                Send
              </button>
            </form>
          </div>
        </main>

        {/* RIGHT CART & ORDER PANEL */}
        <aside
          className={`${
            mobilePanel === 'cart' ? 'flex absolute inset-0 z-30' : 'hidden'
          } lg:flex lg:static w-full lg:w-80 xl:w-96 bg-white border-l border-orange-100/80 flex-col shrink-0`}
        >
          <div className="p-3 border-b border-slate-100 flex items-center gap-2">
            <button
              type="button"
              onClick={() => setRightTab('cart')}
              className={`flex-1 py-2 rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition ${
                rightTab === 'cart'
                  ? 'bg-brand-50 text-brand-700'
                  : 'text-slate-500 hover:bg-slate-50'
              }`}
            >
              <ShoppingBag className="w-4 h-4" />
              Cart ({cart?.item_count || 0})
            </button>
            <button
              type="button"
              onClick={() => setRightTab('orders')}
              className={`flex-1 py-2 rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition ${
                rightTab === 'orders'
                  ? 'bg-brand-50 text-brand-700'
                  : 'text-slate-500 hover:bg-slate-50'
              }`}
            >
              <PackageCheck className="w-4 h-4" />
              Orders ({orders.length})
            </button>
          </div>

          {rightTab === 'cart' ? (
            <div className="flex-1 flex flex-col min-h-0">
              {!cart || cart.items.length === 0 ? (
                <div className="flex-1 flex flex-col items-center justify-center p-6 text-center text-slate-400">
                  <ShoppingBag className="w-10 h-10 mb-3 opacity-30" />
                  <div className="text-sm font-semibold text-slate-600">Your cart is empty</div>
                  <p className="text-xs mt-1">
                    Ask Genie to add dishes or browse restaurants in {user.city}.
                  </p>
                </div>
              ) : (
                <>
                  <div className="p-4 border-b border-slate-100 bg-surface-cream/60">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                      Restaurant
                    </div>
                    <div className="font-bold text-slate-900 text-sm mt-0.5">
                      {cart.restaurant?.name}
                    </div>
                    <div className="text-xs text-slate-500 flex items-center gap-2 mt-0.5">
                      <span>{cart.restaurant?.cuisine}</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3 h-3 text-brand-500" />
                        {cart.eta_minutes} min ETA
                      </span>
                    </div>
                  </div>

                  <div className="flex-1 overflow-y-auto p-4 space-y-3">
                    {cart.items.map((item) => (
                      <div
                        key={item.id}
                        className="p-3 rounded-2xl border border-slate-200/80 bg-white flex items-start justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <div className="font-semibold text-sm text-slate-900 truncate">
                            {item.name}
                          </div>
                          <div className="text-xs text-slate-500 mt-0.5">
                            ₹{item.unit_price} each · Spice {item.spice_level}/5
                          </div>
                          <div className="mt-2 inline-flex items-center gap-1 border border-slate-200 rounded-xl p-0.5">
                            <button
                              type="button"
                              disabled={cartBusy}
                              onClick={() => handleQtyChange(item.id, item.quantity - 1)}
                              className="p-1 rounded-lg hover:bg-slate-100 text-slate-600"
                            >
                              <Minus className="w-3.5 h-3.5" />
                            </button>
                            <span className="px-2 text-xs font-bold text-slate-900">
                              {item.quantity}
                            </span>
                            <button
                              type="button"
                              disabled={cartBusy}
                              onClick={() => handleQtyChange(item.id, item.quantity + 1)}
                              className="p-1 rounded-lg hover:bg-slate-100 text-slate-600"
                            >
                              <Plus className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="font-bold text-sm text-slate-900">₹{item.line_total}</div>
                          <button
                            type="button"
                            disabled={cartBusy}
                            onClick={() => handleQtyChange(item.id, 0)}
                            className="mt-2 text-slate-400 hover:text-rose-600 p-1"
                            title="Remove item"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}

                    {preview && (
                      <div className="p-3.5 rounded-2xl bg-amber-50 border border-amber-200 space-y-2">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
                          <CheckCircle2 className="w-4 h-4 text-amber-600" />
                          Order Preview Ready
                        </div>
                        <div className="text-[11px] font-mono text-amber-800 break-all">
                          ID: {preview.confirmation_id.slice(0, 18)}...
                        </div>
                        <p className="text-xs text-amber-900">{preview.confirmation_prompt}</p>
                        <button
                          type="button"
                          disabled={cartBusy}
                          onClick={handlePlaceOrderFromPreview}
                          className="w-full py-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-bold transition"
                        >
                          Confirm & Place Order (₹{preview.total})
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="p-4 border-t border-slate-100 bg-surface-cream/60 space-y-2">
                    <div className="flex justify-between text-xs text-slate-600">
                      <span>Subtotal</span>
                      <span>₹{cart.subtotal}</span>
                    </div>
                    <div className="flex justify-between text-xs text-slate-600">
                      <span>Delivery Charge</span>
                      <span>{cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee}`}</span>
                    </div>
                    <div className="flex justify-between text-xs text-slate-600">
                      <span>Estimated Delivery</span>
                      <span>{cart.eta_minutes} min</span>
                    </div>
                    <div className="pt-2 border-t border-slate-200 flex justify-between text-sm font-extrabold text-slate-900">
                      <span>Total</span>
                      <span>₹{cart.total}</span>
                    </div>
                    <button
                      type="button"
                      disabled={cartBusy}
                      onClick={() => handlePreviewOrder(false, false)}
                      className="w-full mt-2 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold transition disabled:opacity-50"
                    >
                      {cartBusy ? 'Working...' : 'Preview Order'}
                    </button>
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {orders.length === 0 ? (
                <div className="text-center py-12 text-slate-400 text-xs">
                  No orders placed yet.
                </div>
              ) : (
                orders.map((ord) => {
                  const activeIdx = ORDER_STEPS.indexOf(ord.status)
                  return (
                    <div
                      key={ord.id}
                      className="p-4 rounded-2xl border border-slate-200 bg-white space-y-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-mono text-xs font-bold text-slate-900">
                            {ord.id}
                          </div>
                          <div className="text-xs font-semibold text-slate-700">
                            {ord.restaurant_name}
                          </div>
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            ord.status === 'CANCELLED'
                              ? 'bg-rose-50 text-rose-700'
                              : ord.status === 'DELIVERED'
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-brand-50 text-brand-700'
                          }`}
                        >
                          {ord.status}
                        </span>
                      </div>

                      {ord.status !== 'CANCELLED' && (
                        <div className="grid grid-cols-5 gap-1">
                          {ORDER_STEPS.map((st, idx) => (
                            <div key={st} className="space-y-1">
                              <div
                                className={`h-1.5 rounded-full ${
                                  idx <= activeIdx ? 'bg-brand-500' : 'bg-slate-200'
                                }`}
                              />
                              <div className="text-[9px] text-slate-400 truncate">
                                {st.replace(/_/g, ' ')}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="text-xs text-slate-600 space-y-0.5">
                        {ord.items.map((it, idx) => (
                          <div key={idx} className="flex justify-between">
                            <span>
                              {it.name} × {it.quantity}
                            </span>
                            <span>₹{it.line_total}</span>
                          </div>
                        ))}
                      </div>

                      <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs font-bold text-slate-900">
                        <span>Total: ₹{ord.total}</span>
                        <span>ETA {ord.eta_minutes} min</span>
                      </div>

                      {ord.cancellable && (
                        <button
                          type="button"
                          disabled={cartBusy}
                          onClick={() => handleCancelOrder(ord.id)}
                          className="w-full py-1.5 rounded-xl border border-rose-200 text-rose-600 hover:bg-rose-50 text-xs font-semibold transition"
                        >
                          Cancel Order
                        </button>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          )}
        </aside>
      </div>

      {showExplore && (
        <ExploreModal
          token={token}
          user={user}
          onClose={() => setShowExplore(false)}
          onCartUpdated={(updatedCart) => {
            setCart(updatedCart)
            setRightTab('cart')
          }}
        />
      )}
    </div>
  )
}
