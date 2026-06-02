import { create } from 'zustand'
import type { ChatResult, ToolCall } from './api'

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  toolCalls?: ToolCall[]
  timestamp: string
  messageId?: string
  images?: string[]
}

interface ChatState {
  messages: Message[]
  sessionId: string | null
  isLoading: boolean
  error: string | null

  addMessage: (msg: Message) => void
  setLoading: (loading: boolean) => void
  setError: (error: string | null) => void
  setSessionId: (id: string) => void
  clearMessages: () => void
  updateLastAssistant: (content: string, toolCalls?: ToolCall[], messageId?: string) => void
}

export const useChatStore = create<ChatState>((set, get) => ({
  messages: [],
  sessionId: null,
  isLoading: false,
  error: null,

  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  setLoading: (loading) => set({ isLoading: loading }),
  setError: (error) => set({ error }),
  setSessionId: (id) => set({ sessionId: id }),
  clearMessages: () => set({ messages: [], sessionId: null, error: null }),

  updateLastAssistant: (content, toolCalls, messageId) => {
    const messages = [...get().messages]
    const lastIdx = messages.length - 1
    if (lastIdx >= 0 && messages[lastIdx].role === 'assistant') {
      messages[lastIdx] = {
        ...messages[lastIdx],
        content: messages[lastIdx].content + content,
        toolCalls: (toolCalls && toolCalls.length > 0) ? toolCalls : messages[lastIdx].toolCalls,
        messageId: messageId || messages[lastIdx].messageId,
      }
      set({ messages })
    }
  },
}))

interface SettingsState {
  apiBaseUrl: string
  model: string
  maxIterations: number
  darkMode: boolean
  setApiBaseUrl: (url: string) => void
  setModel: (model: string) => void
  setMaxIterations: (n: number) => void
  toggleDarkMode: () => void
}

export const useSettingsStore = create<SettingsState>((set) => ({
  apiBaseUrl: localStorage.getItem('api_base_url') || 'http://localhost:8000',
  model: localStorage.getItem('model') || 'gpt-4o',
  maxIterations: Number(localStorage.getItem('max_iterations') || '10'),
  darkMode: localStorage.getItem('dark_mode') === 'true',

  setApiBaseUrl: (url) => { localStorage.setItem('api_base_url', url); set({ apiBaseUrl: url }) },
  setModel: (model) => { localStorage.setItem('model', model); set({ model }) },
  setMaxIterations: (n) => { localStorage.setItem('max_iterations', String(n)); set({ maxIterations: n }) },
  toggleDarkMode: () => set((s) => {
    const next = !s.darkMode
    localStorage.setItem('dark_mode', String(next))
    window.dispatchEvent(new Event('dark-mode-change'))
    return { darkMode: next }
  }),
}))
