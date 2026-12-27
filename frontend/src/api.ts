import type {
  Cart,
  ChatMessage,
  ChatResponse,
  ChatSessionSummary,
  DietType,
  Dish,
  Order,
  OrderPreview,
  Restaurant,
  ToolCallTrace,
  User,
} from './types'

const API_BASE = import.meta.env.VITE_API_BASE_URL || ''

export class ApiError extends Error {
  status: number
  code?: string
  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (!res.ok) {
    let message = `Request failed (${res.status})`
    let code: string | undefined
    try {
      const data = await res.json()
      message = data.detail || data.message || message
      code = data.error
    } catch {
      // ignore non-json error
    }
    throw new ApiError(message, res.status, code)
  }

  return (await res.json()) as T
}

export const api = {
  signup(payload: {
    email: string
    password: string
    name: string
    diet: DietType
    allergens: string[]
    city: string
    budget: number
  }) {
    return request<{ token: string; user: User }>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  login(payload: { email: string; password: string }) {
    return request<{ token: string; user: User }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  evalToken(payload: {
    diet: DietType
    allergens: string[]
    city: string
    budget: number
  }) {
    return request<{ token: string; user_id: string }>('/api/eval/token', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  getMe(token: string) {
    return request<User>('/api/auth/me', {}, token)
  },

  updateProfile(
    token: string,
    payload: Partial<Pick<User, 'name' | 'diet' | 'allergens' | 'city' | 'budget'>>
  ) {
    return request<User>(
      '/api/profile',
      { method: 'PUT', body: JSON.stringify(payload) },
      token
    )
  },

  getRestaurants(token: string, params: Record<string, string | number | boolean | undefined>) {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v))
    })
    return request<{ restaurants: Restaurant[]; count: number }>(
      `/api/restaurants?${qs.toString()}`,
      {},
      token
    )
  },

  getMenu(token: string, restaurantId: string) {
    return request<{ restaurant: Restaurant; dishes: Dish[] }>(
      `/api/restaurants/${restaurantId}/menu`,
      {},
      token
    )
  },

  getCart(token: string) {
    return request<Cart>('/api/cart', {}, token)
  },

  addToCart(token: string, dish_id: string, quantity = 1, replace_cart = false) {
    return request<Cart>(
      '/api/cart/items',
      {
        method: 'POST',
        body: JSON.stringify({ dish_id, quantity, replace_cart }),
      },
      token
    )
  },

  updateCartItem(token: string, itemId: number, quantity: number) {
    return request<Cart>(
      `/api/cart/items/${itemId}`,
      {
        method: 'PUT',
        body: JSON.stringify({ quantity }),
      },
      token
    )
  },

  removeCartItem(token: string, itemId: number) {
    return request<Cart>(`/api/cart/items/${itemId}`, { method: 'DELETE' }, token)
  },

  clearCart(token: string) {
    return request<Cart>('/api/cart', { method: 'DELETE' }, token)
  },

  previewOrder(
    token: string,
    options: { high_value_approved?: boolean; budget_override_approved?: boolean } = {}
  ) {
    return request<OrderPreview>(
      '/api/orders/preview',
      { method: 'POST', body: JSON.stringify(options) },
      token
    )
  },

  placeOrder(
    token: string,
    payload: {
      confirmation_id: string
      high_value_approved?: boolean
      budget_override_approved?: boolean
    }
  ) {
    return request<Order>(
      '/api/orders',
      { method: 'POST', body: JSON.stringify(payload) },
      token
    )
  },

  listOrders(token: string) {
    return request<{ orders: Order[] }>('/api/orders', {}, token)
  },

  trackOrder(token: string, orderId: string) {
    return request<Order>(`/api/orders/${orderId}`, {}, token)
  },

  cancelOrder(token: string, orderId: string) {
    return request<Order>(`/api/orders/${orderId}/cancel`, { method: 'POST' }, token)
  },

  listSessions(token: string) {
    return request<{ sessions: ChatSessionSummary[] }>('/api/chat/sessions', {}, token)
  },

  createSession(token: string) {
    return request<ChatSessionSummary>('/api/chat/sessions', { method: 'POST' }, token)
  },

  getSession(token: string, sessionId: string) {
    return request<{ id: string; title: string; messages: ChatMessage[] }>(
      `/api/chat/sessions/${sessionId}`,
      {},
      token
    )
  },

  deleteSession(token: string, sessionId: string) {
    return request<{ ok: boolean }>(`/api/chat/sessions/${sessionId}`, { method: 'DELETE' }, token)
  },

  async streamChat(
    token: string,
    payload: { session_id?: string | null; message: string },
    handlers: {
      onToolCall?: (tc: ToolCallTrace) => void
      onDelta?: (chunk: string) => void
      onDone?: (resp: ChatResponse) => void
    }
  ): Promise<ChatResponse> {
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ ...payload, stream: true }),
    })

    if (!res.ok || !res.body) {
      let msg = `Chat error (${res.status})`
      try {
        const d = await res.json()
        msg = d.detail || d.message || msg
      } catch {
        // ignore
      }
      throw new ApiError(msg, res.status)
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let finalPayload: ChatResponse | null = null

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n\n')
      buffer = lines.pop() || ''
      for (const block of lines) {
        const dataLine = block
          .split('\n')
          .find((l) => l.startsWith('data: '))
        if (!dataLine) continue
        const jsonStr = dataLine.slice(6)
        const evt = JSON.parse(jsonStr)
        if (evt.type === 'tool_call') {
          handlers.onToolCall?.(evt.tool_call)
        } else if (evt.type === 'delta') {
          handlers.onDelta?.(evt.content)
        } else if (evt.type === 'done') {
          finalPayload = evt.payload as ChatResponse
          handlers.onDone?.(finalPayload)
        }
      }
    }

    if (!finalPayload) {
      throw new ApiError('Stream ended unexpectedly', 500)
    }
    return finalPayload
  },
}
