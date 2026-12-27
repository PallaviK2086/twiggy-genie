import React, { useState } from 'react'
import { Sparkles, ShieldCheck, ArrowRight, Loader2 } from 'lucide-react'
import { api, ApiError } from '../api'
import type { DietType, User } from '../types'

interface AuthPanelProps {
  onAuthenticated: (token: string, user: User) => void
}

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const DIETS: { value: DietType; label: string }[] = [
  { value: 'veg', label: 'Vegetarian' },
  { value: 'jain', label: 'Jain' },
  { value: 'eggetarian', label: 'Eggetarian' },
  { value: 'nonveg', label: 'Non-Veg' },
]
const ALLERGENS = ['peanut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish', 'tree_nut']

export const AuthPanel: React.FC<AuthPanelProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'signup'>('signup')
  const [name, setName] = useState('Aarav Sharma')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [diet, setDiet] = useState<DietType>('veg')
  const [budget, setBudget] = useState(500)
  const [allergens, setAllergens] = useState<string[]>(['peanut'])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      if (mode === 'signup') {
        const res = await api.signup({
          name,
          email,
          password,
          diet,
          allergens,
          city,
          budget,
        })
        onAuthenticated(res.token, res.user)
      } else {
        const res = await api.login({ email, password })
        onAuthenticated(res.token, res.user)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  const handleQuickDemo = async () => {
    setError(null)
    setLoading(true)
    try {
      const ev = await api.evalToken({ diet, allergens, city, budget })
      const user = await api.getMe(ev.token)
      onAuthenticated(ev.token, user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not start demo session')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-surface-cream flex items-center justify-center p-4">
      <div className="max-w-4xl w-full grid md:grid-cols-5 bg-white rounded-3xl shadow-xl border border-orange-100 overflow-hidden">
        <div className="md:col-span-2 bg-gradient-to-br from-brand-500 via-brand-600 to-amber-600 text-white p-8 flex flex-col justify-between">
          <div>
            <div className="inline-flex items-center gap-2 bg-white/15 backdrop-blur px-3 py-1.5 rounded-full text-xs font-semibold tracking-wide mb-6">
              <Sparkles className="w-3.5 h-3.5" />
              Twiggy + Genie AI
            </div>
            <h1 className="text-3xl font-extrabold leading-tight mb-3">
              Order smarter, safer, faster.
            </h1>
            <p className="text-orange-50/90 text-sm leading-relaxed">
              Genie searches 120 restaurants and 3,000 dishes, strictly enforces your diet & allergen guardrails, and previews every order before confirmation.
            </p>
          </div>
          <div className="mt-8 space-y-3 text-xs text-orange-50/95">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>Code-enforced allergen & diet protection</span>
            </div>
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>Live MCP tool trace & cryptographic confirmation</span>
            </div>
          </div>
        </div>

        <div className="md:col-span-3 p-7 md:p-8">
          <div className="flex items-center justify-between mb-5">
            <div className="inline-flex bg-surface-sand p-1 rounded-xl">
              <button
                type="button"
                onClick={() => setMode('signup')}
                className={`px-4 py-1.5 rounded-lg text-sm font-semibold transition ${
                  mode === 'signup' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
                }`}
              >
                Create Account
              </button>
              <button
                type="button"
                onClick={() => setMode('login')}
                className={`px-4 py-1.5 rounded-lg text-sm font-semibold transition ${
                  mode === 'login' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
                }`}
              >
                Sign In
              </button>
            </div>
            <button
              type="button"
              onClick={handleQuickDemo}
              disabled={loading}
              className="text-xs font-semibold text-brand-600 hover:text-brand-700 underline underline-offset-4"
            >
              Instant Demo Session
            </button>
          </div>

          {error && (
            <div className="mb-4 rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-sm text-red-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === 'signup' && (
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-500"
                />
              </div>
            )}

            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Email</label>
                <input
                  type="email"
                  required
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-500"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  placeholder="Min 6 chars"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-500"
                />
              </div>
            </div>

            {mode === 'signup' && (
              <>
                <div className="grid sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">City</label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-500"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">
                      Default Budget (₹)
                    </label>
                    <input
                      type="number"
                      min={50}
                      max={20000}
                      value={budget}
                      onChange={(e) => setBudget(Number(e.target.value) || 500)}
                      className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500/30 focus:border-brand-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                    Dietary Preference
                  </label>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {DIETS.map((d) => (
                      <button
                        key={d.value}
                        type="button"
                        onClick={() => setDiet(d.value)}
                        className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition ${
                          diet === d.value
                            ? 'bg-brand-50 border-brand-500 text-brand-700'
                            : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                        }`}
                      >
                        {d.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                    Allergen Exclusions
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {ALLERGENS.map((a) => (
                      <button
                        key={a}
                        type="button"
                        onClick={() => toggleAllergen(a)}
                        className={`px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                          allergens.includes(a)
                            ? 'bg-rose-50 border-rose-400 text-rose-700'
                            : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                        }`}
                      >
                        {allergens.includes(a) ? `No ${a}` : a}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full mt-2 inline-flex items-center justify-center gap-2 rounded-xl bg-brand-500 hover:bg-brand-600 text-white font-semibold py-2.5 px-4 transition shadow-sm shadow-brand-500/20 disabled:opacity-60"
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <ArrowRight className="w-4 h-4" />}
              {mode === 'signup' ? 'Start Ordering with Genie' : 'Sign In'}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
