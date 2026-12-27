import { useEffect, useRef, useState } from 'react'
import { Mic, Volume2 } from 'lucide-react'
import { speechCapabilities } from '../experience'

interface SpeechResultEvent {
  resultIndex: number
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>
}

interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: SpeechResultEvent) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start: () => void
  abort: () => void
}

type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition
  webkitSpeechRecognition?: new () => Recognition
}

export function VoiceControls({
  onTranscript, reply, disabled,
}: {
  onTranscript: (text: string) => void
  reply: string
  disabled: boolean
}) {
  const speechWindow = window as SpeechWindow
  const RecognitionClass = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition
  const canSpeak = speechCapabilities(speechWindow).output
  const recognition = useRef<Recognition | null>(null)
  const [listening, setListening] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => () => {
    recognition.current?.abort()
    if (canSpeak) window.speechSynthesis.cancel()
  }, [canSpeak])

  const listen = () => {
    if (!RecognitionClass) return
    if (listening) {
      recognition.current?.abort()
      setListening(false)
      return
    }
    setError('')
    const instance = new RecognitionClass()
    instance.lang = 'en-IN'
    instance.continuous = false
    instance.interimResults = false
    instance.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) onTranscript(event.results[i][0].transcript)
      }
    }
    instance.onerror = () => {
      setError('Voice input unavailable. You can still type your message.')
      setListening(false)
    }
    instance.onend = () => setListening(false)
    recognition.current = instance
    try {
      instance.start()
      setListening(true)
    } catch {
      setError('Voice input unavailable. You can still type your message.')
      setListening(false)
    }
  }

  const read = () => {
    if (!canSpeak || !reply) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(reply)
    utterance.lang = 'en-IN'
    window.speechSynthesis.speak(utterance)
  }

  return (
    <div className="flex items-center gap-1">
      {RecognitionClass ? (
        <button type="button" onClick={listen} disabled={disabled}
          aria-label={listening ? 'Stop voice input' : 'Start voice input'}
          aria-pressed={listening} className="p-2 text-slate-600 disabled:opacity-50">
          <Mic className={`w-4 h-4 ${listening ? 'text-red-600' : ''}`} />
        </button>
      ) : <span className="text-xs text-slate-500">Voice unavailable</span>}
      {canSpeak && (
        <button type="button" onClick={read} disabled={!reply}
          aria-label="Read last reply aloud" className="p-2 text-slate-600 disabled:opacity-40">
          <Volume2 className="w-4 h-4" />
        </button>
      )}
      {error && <span role="status" className="text-xs text-red-700">{error}</span>}
    </div>
  )
}
