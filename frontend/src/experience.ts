import type { Order } from './types'

export function orderStatusNotice(previous: Order, updated: Order): string | null {
  if (previous.id !== updated.id || previous.status === updated.status) return null
  const status = updated.status.toLowerCase().replace(/_/g, ' ')
  return `Order ${updated.id} from ${updated.restaurant_name} is now ${status}.`
}

export function speechCapabilities(browser: {
  SpeechRecognition?: unknown
  webkitSpeechRecognition?: unknown
  speechSynthesis?: unknown
  SpeechSynthesisUtterance?: unknown
}) {
  return {
    input: typeof (browser.SpeechRecognition ?? browser.webkitSpeechRecognition) === 'function',
    output: !!browser.speechSynthesis && typeof browser.SpeechSynthesisUtterance === 'function',
  }
}

export function appendTranscript(current: string, transcript: string): string {
  return (current + ' ' + transcript).trim()
}
