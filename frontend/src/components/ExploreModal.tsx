import React, { useEffect, useState } from 'react'
import { X, Search, Star, Clock, ShieldAlert, Plus, Loader2 } from 'lucide-react'
import { api, ApiError } from '../api'
import type { Cart, Dish, Restaurant, User } from '../types'

interface ExploreModalProps {
  token: string
  user: User
  onClose: () => void
  onCartUpdated: (cart: Cart) => void
}

export const ExploreModal: React.FC<ExploreModalProps> = ({
  token,
  user,
  onClose,
  onCartUpdated,
}) => {
  const [restaurants, setRestaurants] = useState<Restaurant[]>([])
  const [selectedRest, setSelectedRest] = useState<Restaurant | null>(null)
  const [dishes, setDishes] = useState<Dish[]>([])
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [addingId, setAddingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadRestaurants = async (q = query) => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.getRestaurants(token, { city: user.city, q, limit: 30 })
      setRestaurants(res.restaurants)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to load restaurants')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadRestaurants('')
  }, [user.city])

  const openMenu = async (r: Restaurant) => {
    setSelectedRest(r)
    setLoading(true)
    setError(null)
    try {
      const res = await api.getMenu(token, r.id)
      setDishes(res.dishes)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to load menu')
    } finally {
      setLoading(false)
    }
  }

  const handleAdd = async (dish: Dish) => {
    setAddingId(dish.id)
    setError(null)
    try {
      const cart = await api.addToCart(token, dish.id, 1, false)
      onCartUpdated(cart)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'CART_RESTAURANT_CONFLICT') {
        if (!window.confirm('Replace your existing cart with this dish?')) return
        try {
          const cart = await api.addToCart(token, dish.id, 1, true)
          onCartUpdated(cart)
          return
        } catch (err2) {
          setError(err2 instanceof ApiError ? err2.message : 'Could not add item')
        }
      } else {
        setError(e instanceof ApiError ? e.message : 'Could not add item')
      }
    } finally {
      setAddingId(null)
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-3xl w-full max-w-4xl max-h-[85vh] flex flex-col shadow-2xl border border-slate-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              {selectedRest ? `${selectedRest.name} — Menu` : `Explore Restaurants in ${user.city}`}
            </h2>
            <p className="text-xs text-slate-500">
              Profile guardrails active: {user.diet.toUpperCase()}
              {user.allergens.length ? ` · No ${user.allergens.join(', ')}` : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {selectedRest && (
              <button
                type="button"
                onClick={() => {
                  setSelectedRest(null)
                  setError(null)
                }}
                className="px-3 py-1.5 text-xs font-semibold rounded-xl border border-slate-200 hover:bg-slate-50"
              >
                All Restaurants
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-xl hover:bg-slate-100 text-slate-500"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {!selectedRest && (
          <div className="px-6 py-3 border-b border-slate-100 bg-surface-cream">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                loadRestaurants(query)
              }}
              className="flex gap-2"
            >
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search restaurant, cuisine, or dish..."
                  className="w-full pl-9 pr-3 py-2 text-sm rounded-xl border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                />
              </div>
              <button
                type="submit"
                className="px-4 py-2 rounded-xl bg-brand-500 text-white text-sm font-semibold hover:bg-brand-600"
              >
                Search
              </button>
            </form>
          </div>
        )}

        {error && (
          <div className="mx-6 mt-3 rounded-xl bg-red-50 border border-red-200 px-3.5 py-2 text-xs text-red-700 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            {error}
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-6">
          {loading ? (
            <div className="flex items-center justify-center py-12 text-slate-500 gap-2">
              <Loader2 className="w-5 h-5 animate-spin text-brand-500" />
              Loading...
            </div>
          ) : !selectedRest ? (
            <div className="grid sm:grid-cols-2 gap-3.5">
              {restaurants.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => openMenu(r)}
                  className="text-left p-4 rounded-2xl border border-slate-200 hover:border-brand-300 hover:bg-brand-50/30 transition"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-bold text-slate-900 text-sm">{r.name}</div>
                      <div className="text-xs text-slate-500">
                        {r.cuisine} · {r.city}
                      </div>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                        r.is_open ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                      }`}
                    >
                      {r.is_open ? 'Open' : 'Closed'}
                    </span>
                  </div>
                  <div className="mt-3 flex items-center gap-3 text-xs text-slate-600">
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-400" />
                      {r.rating}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-slate-400" />
                      ~{r.min_eta_minutes || r.travel_minutes + 15} min
                    </span>
                    {r.min_dish_price && <span>From ₹{r.min_dish_price}</span>}
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              {dishes.map((d) => {
                const blocked = d.is_safe_for_user === false || !selectedRest.is_open
                return (
                  <div
                    key={d.id}
                    className={`p-4 rounded-2xl border flex items-center justify-between gap-4 ${
                      blocked ? 'border-slate-100 bg-slate-50/70 opacity-75' : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className={`w-2.5 h-2.5 rounded-full ${
                            d.veg_type === 'veg'
                              ? 'bg-emerald-500'
                              : d.veg_type === 'egg'
                                ? 'bg-amber-500'
                                : 'bg-rose-500'
                          }`}
                        />
                        <span className="font-semibold text-sm text-slate-900">{d.name}</span>
                        {d.jain_friendly && (
                          <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-semibold">
                            Jain
                          </span>
                        )}
                        <span className="text-[11px] text-slate-500">
                          Spice {d.spice_level}/5 · ETA {d.eta_minutes} min
                        </span>
                      </div>
                      <div className="mt-1 text-xs text-slate-500">
                        ₹{d.price} · Rating {d.rating}
                        {d.allergens.length > 0 && ` · Allergens: ${d.allergens.join(', ')}`}
                      </div>
                      {d.safety_reason && (
                        <div className="mt-1 text-[11px] text-rose-600 font-medium">
                          Blocked: {d.safety_reason}
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={blocked || addingId === d.id}
                      onClick={() => handleAdd(d)}
                      className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-brand-500 text-white hover:bg-brand-600 disabled:bg-slate-200 disabled:text-slate-500 transition"
                    >
                      {addingId === d.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Plus className="w-3.5 h-3.5" />
                      )}
                      {selectedRest.is_open ? 'Add' : 'Closed'}
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
