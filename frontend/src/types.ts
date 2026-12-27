export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export interface User {
  id: string
  email: string
  name: string
  diet: DietType
  allergens: string[]
  city: string
  budget: number
  is_eval?: boolean
}

export interface ToolCallTrace {
  tool: string
  args: Record<string, unknown>
  ok: boolean
  duration_ms: number
  summary: string
}

export interface ChatMessage {
  id: string | number
  role: 'user' | 'assistant'
  content: string
  tool_calls?: ToolCallTrace[]
  created_at?: string
}

export interface ChatSessionSummary {
  id: string
  title: string
  created_at?: string
  updated_at?: string
}

export interface Restaurant {
  id: string
  name: string
  city: string
  cuisine: string
  description: string
  rating: number
  open_hours: string
  is_open: boolean
  price_band: number
  travel_minutes: number
  min_dish_price?: number
  min_eta_minutes?: number
  matching_dishes_count?: number
}

export interface Dish {
  id: string
  restaurant_id: string
  restaurant_name: string
  name: string
  veg_type: 'veg' | 'egg' | 'nonveg'
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  price: number
  prep_minutes: number
  eta_minutes: number
  rating: number
  is_safe_for_user?: boolean
  safety_reason?: string | null
}

export interface CartItem {
  id: number
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  prep_minutes: number
  eta_minutes: number
}

export interface Cart {
  user_id: string
  restaurant: Restaurant | null
  items: CartItem[]
  item_count: number
  subtotal: number
  delivery_fee: number
  total: number
  eta_minutes: number
  currency: string
}

export interface OrderPreview {
  confirmation_id: string
  expires_at: string
  expires_in_seconds: number
  restaurant: Restaurant
  items: CartItem[]
  subtotal: number
  delivery_fee: number
  total: number
  eta_minutes: number
  delivery_city: string
  confirmation_prompt: string
}

export interface Order {
  id: string
  restaurant_id: string
  restaurant_name: string
  confirmation_id: string
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'
  items: CartItem[]
  subtotal: number
  delivery_fee: number
  total: number
  eta_minutes: number
  delivery_city: string
  cancellable: boolean
  created_at?: string
  status_updated_at?: string
}

export interface ChatResponse {
  session_id: string
  provider: string
  reply: string
  tool_calls: ToolCallTrace[]
  cart: Cart
  pending_confirmation_id?: string | null
  last_order_id?: string | null
}
