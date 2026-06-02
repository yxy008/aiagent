import { useRef, useEffect, useCallback } from 'react'
import { Typography, Card, Button } from 'antd'
import { SearchOutlined, CalculatorOutlined, CloudOutlined, LineChartOutlined, ReloadOutlined } from '@ant-design/icons'
import { useSearchParams } from 'react-router-dom'
import MessageBubble from '../components/MessageBubble'
import ChatInput from '../components/ChatInput'
import { useChatStore } from '../utils/store'
import { sendMessage, getSession } from '../utils/api'

const { Text } = Typography

const featureCards = [
  {
    icon: <SearchOutlined style={{ fontSize: 28, color: '#1677ff' }} />,
    title: '网络搜索',
    description: '实时搜索互联网信息，获取最新资讯',
    prompt: '帮我搜索一下今天的重要新闻',
  },
  {
    icon: <CalculatorOutlined style={{ fontSize: 28, color: '#52c41a' }} />,
    title: '数学计算',
    description: '安全沙箱执行数学表达式，支持复杂运算',
    prompt: '帮我计算 (1234 * 5678) / 90 的结果',
  },
  {
    icon: <CloudOutlined style={{ fontSize: 28, color: '#faad14' }} />,
    title: '天气查询',
    description: '查询全球城市天气，支持多日预报',
    prompt: '查询北京今天的天气情况',
  },
  {
    icon: <LineChartOutlined style={{ fontSize: 28, color: '#eb2f96' }} />,
    title: '股票分析',
    description: '获取股票行情数据，辅助投资决策',
    prompt: '查询苹果公司(AAPL)的最新股价',
  },
]

export default function ChatPage() {
  const {
    messages, isLoading, error, sessionId,
    addMessage, setLoading, setError, setSessionId, clearMessages, updateLastAssistant,
  } = useChatStore()
  const bottomRef = useRef<HTMLDivElement>(null)
  const [searchParams, setSearchParams] = useSearchParams()
  const loadedSessionRef = useRef<string | null>(null)
  const skipLoadRef = useRef(false)

  const loadSessionHistory = useCallback((sid: string) => {
    if (loadedSessionRef.current === sid) return
    loadedSessionRef.current = sid
    clearMessages()
    setLoading(true)
    setError(null)
    getSession(sid)
      .then((res: any) => {
        const history = res?.messages ?? res?.history ?? []
        history.forEach((msg: any) => {
          if (msg.role === 'tool') return
          let toolCalls: any[] | undefined
          if (msg.tool_calls && Array.isArray(msg.tool_calls) && msg.tool_calls.length > 0) {
            toolCalls = msg.tool_calls.map((tc: any) => ({
              tool: tc.function?.name || tc.tool || tc.name,
              arguments: typeof tc.function?.arguments === 'string'
                ? JSON.parse(tc.function.arguments)
                : tc.function?.arguments || tc.arguments,
              result_summary: tc.result_summary,
              error: tc.error,
              iteration: tc.iteration,
              duration_ms: tc.duration_ms,
            }))
          }
          addMessage({
            id: msg.id || crypto.randomUUID(),
            role: msg.role === 'system' ? 'assistant' : msg.role,
            content: msg.content || '',
            timestamp: msg.timestamp || new Date().toISOString(),
            toolCalls,
            messageId: msg.message_id,
          })
        })
        setSessionId(sid)
      })
      .catch(() => {
        setError('加载会话历史失败')
      })
      .finally(() => {
        setLoading(false)
      })
  }, [clearMessages, setLoading, setError, addMessage, setSessionId])

  const retryLoadSession = useCallback((sid: string) => {
    loadedSessionRef.current = null
    loadSessionHistory(sid)
  }, [loadSessionHistory])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const currentSessionId = searchParams.get('session_id')

  useEffect(() => {
    if (skipLoadRef.current) {
      skipLoadRef.current = false
      return
    }
    if (currentSessionId) {
      loadSessionHistory(currentSessionId)
    } else if (loadedSessionRef.current !== null) {
      loadedSessionRef.current = null
      clearMessages()
      setSessionId('')
    }
  }, [currentSessionId, loadSessionHistory, clearMessages, setSessionId])

  const handleSend = async (text: string, images?: string[]) => {
    const userMsg = {
      id: crypto.randomUUID(),
      role: 'user' as const,
      content: text,
      timestamp: new Date().toISOString(),
      images: images,
    }
    addMessage(userMsg)

    const assistantMsg = {
      id: crypto.randomUUID(),
      role: 'assistant' as const,
      content: '',
      timestamp: new Date().toISOString(),
    }
    addMessage(assistantMsg)

    setLoading(true)
    setError(null)

    try {
      let result: any
      if (images && images.length > 0) {
        const { multimodalChat } = await import('../utils/api')
        result = await multimodalChat(text, images, sessionId || undefined)
      } else {
        const useStream = localStorage.getItem('stream_mode') !== 'false'
        if (useStream) {
          result = await new Promise<any>((resolve, reject) => {
            const body = JSON.stringify({
              message: text,
              session_id: sessionId || undefined,
              stream: true,
              model: localStorage.getItem('model') || undefined,
            })
            fetch('/api/agent/chat/stream', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body,
            }).then((resp) => {
              if (!resp.ok) {
                reject(new Error(`HTTP ${resp.status}`))
                return
              }
              const reader = resp.body?.getReader()
              if (!reader) {
                reject(new Error('No reader'))
                return
              }
              const decoder = new TextDecoder()
              let buffer = ''
              let finalResult: any = { response: '', tool_calls: [], iterations: 0, message_id: '' }

              const processChunk = async () => {
                try {
                  while (true) {
                    const { done, value } = await reader.read()
                    if (done) break
                    buffer += decoder.decode(value, { stream: true })
                    const lines = buffer.split('\n')
                    buffer = lines.pop() || ''

                    for (const line of lines) {
                      if (line.startsWith('event: ')) continue
                      if (line.startsWith('data: ')) {
                        try {
                          const data = JSON.parse(line.slice(6))
                          if (data.response) {
                            finalResult.response = data.response
                            updateLastAssistant(data.response, undefined, undefined)
                          }
                          if (data.session_id) finalResult.session_id = data.session_id
                          if (data.message_id) finalResult.message_id = data.message_id
                          if (data.iterations) finalResult.iterations = data.iterations
                          if (data.tool_calls) finalResult.tool_calls = data.tool_calls
                        } catch {}
                      }
                    }
                  }
                  resolve(finalResult)
                } catch (e) {
                  reject(e)
                }
              }
              processChunk()
            }).catch(reject)
          })
        } else {
          result = await sendMessage({
            message: text,
            session_id: sessionId || undefined,
            stream: false,
            model: localStorage.getItem('model') || undefined,
            history: messages.map((m) => ({ role: m.role, content: m.content })),
          })
        }
      }

      if (result.session_id) {
        setSessionId(result.session_id)
        loadedSessionRef.current = result.session_id
        if (!currentSessionId) {
          skipLoadRef.current = true
          setSearchParams({ session_id: result.session_id })
        }
      }

      updateLastAssistant(
        result.response,
        result.tool_calls?.map((tc) => ({
          tool: tc.tool,
          arguments: tc.arguments,
          result_summary: tc.result_summary,
          error: tc.error,
          iteration: tc.iteration,
          duration_ms: tc.duration_ms,
        })),
        result.message_id,
      )
    } catch (e: any) {
      const errMsg = e?.response?.data?.detail || e?.message || 'Request failed'
      setError(errMsg)
      updateLastAssistant(`Error: ${errMsg}`)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100%',
      maxWidth: 900,
      margin: '0 auto',
    }}>
      <div style={{
        flex: 1,
        overflow: 'auto',
        padding: '16px 24px',
      }}>
        {messages.length === 0 && (
          <div style={{
            textAlign: 'center',
            marginTop: '12vh',
            color: '#a1a1aa',
          }}>
            <h1 style={{ fontSize: 28, color: '#18181b', marginBottom: 8 }}>
              AI 智能体平台
            </h1>
            <Text type="secondary" style={{ fontSize: 15 }}>
              支持网络搜索、数学计算、天气查询、股票分析等多种工具
            </Text>
            <div style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1fr',
              gap: 16,
              maxWidth: 520,
              margin: '32px auto 0',
            }}>
              {featureCards.map((card) => (
                <Card
                  key={card.title}
                  hoverable
                  onClick={() => handleSend(card.prompt)}
                  style={{
                    cursor: 'pointer',
                    textAlign: 'left',
                    transition: 'transform 0.2s, box-shadow 0.2s',
                  }}
                  styles={{ body: { padding: '16px 20px' } }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.transform = 'translateY(-4px)'
                    e.currentTarget.style.boxShadow = '0 4px 12px rgba(0,0,0,0.1)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.transform = 'translateY(0)'
                    e.currentTarget.style.boxShadow = 'none'
                  }}
                >
                  <div style={{ marginBottom: 8 }}>{card.icon}</div>
                  <div style={{ fontWeight: 600, color: '#18181b', marginBottom: 4 }}>{card.title}</div>
                  <div style={{ fontSize: 13, color: '#71717a', lineHeight: 1.5 }}>{card.description}</div>
                </Card>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <MessageBubble key={msg.id} msg={msg} />
        ))}

        {error && (
          <div style={{ textAlign: 'center', padding: 8 }}>
            <Text type="danger">{error}</Text>
            <Button
              type="link"
              icon={<ReloadOutlined />}
              onClick={() => {
                if (currentSessionId && error === '加载会话历史失败') {
                  retryLoadSession(currentSessionId)
                } else {
                  const lastUserMsg = [...messages].reverse().find((m) => m.role === 'user')
                  if (lastUserMsg) handleSend(lastUserMsg.content)
                }
              }}
              style={{ marginLeft: 8 }}
            >
              重试
            </Button>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      <ChatInput
        onSend={handleSend}
        onClear={clearMessages}
        isLoading={isLoading}
        showHints={messages.length === 0}
      />
    </div>
  )
}
