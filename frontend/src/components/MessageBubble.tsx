import { useState, useRef } from 'react'
import { Typography, Button, Space, Tooltip, message, Avatar, Tag, Image, Collapse } from 'antd'
import { LikeOutlined, DislikeOutlined, CopyOutlined, ToolOutlined, CheckCircleOutlined, CloseCircleOutlined, ClockCircleOutlined, SoundOutlined, RightOutlined, DownOutlined, FileTextOutlined, ThunderboltOutlined, MessageOutlined } from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism'
import type { Message, RoundInfo, ContextMessage } from '../utils/store'
import { submitFeedback } from '../utils/api'

const { Text } = Typography

interface Props {
  msg: Message
}

const codeBlockStyle: React.CSSProperties = {
  display: 'block',
  marginTop: 4,
  padding: '6px 8px',
  background: '#f1f3f5',
  borderRadius: 6,
  fontSize: 11,
  fontFamily: 'monospace',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-all',
  color: '#343a40',
  maxHeight: 300,
  overflow: 'auto',
  border: '1px solid #dee2e6',
}

const resultBlockStyle: React.CSSProperties = {
  marginTop: 4,
  padding: '8px 10px',
  background: '#f0fdf4',
  borderRadius: 6,
  fontSize: 11,
  fontFamily: 'monospace',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-all',
  color: '#166534',
  border: '1px solid #bbf7d0',
  maxHeight: 300,
  overflow: 'auto',
}

const errorBlockStyle: React.CSSProperties = {
  marginTop: 4,
  padding: '8px 10px',
  background: '#fef2f2',
  borderRadius: 6,
  fontSize: 11,
  fontFamily: 'monospace',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-all',
  color: '#991b1b',
  border: '1px solid #fecaca',
}

export default function MessageBubble({ msg }: Props) {
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(null)
  const [expandedTools, setExpandedTools] = useState<Set<number>>(new Set())
  const [expandedRawResponses, setExpandedRawResponses] = useState<Set<number>>(new Set())
  const [expandedContext, setExpandedContext] = useState(false)
  const [expandedSystemPrompt, setExpandedSystemPrompt] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const isUser = msg.role === 'user'

  const hasRounds = !!(msg.rounds && msg.rounds.length > 0)
  const hasSystemPrompt = !!msg.systemPrompt
  const hasMessagesContext = !!(msg.messagesContext && msg.messagesContext.length > 0)

  const handleCopy = () => {
    navigator.clipboard.writeText(msg.content)
    message.success('已复制到剪贴板')
  }

  const handleFeedback = async (type: 'up' | 'down') => {
    if (!msg.messageId) return
    setFeedback(type)
    try {
      await submitFeedback(msg.messageId, 'thumbs', type === 'up' ? 1 : 0)
      message.success(type === 'up' ? '感谢你的反馈！' : '反馈已记录')
    } catch {
      message.error('反馈提交失败')
    }
  }

  const toggleToolExpand = (index: number) => {
    setExpandedTools(prev => {
      const next = new Set(prev)
      if (next.has(index)) next.delete(index)
      else next.add(index)
      return next
    })
  }

  const toggleRawResponse = (round: number) => {
    setExpandedRawResponses(prev => {
      const next = new Set(prev)
      if (next.has(round)) next.delete(round)
      else next.add(round)
      return next
    })
  }

  const handleTTS = async () => {
    if (isSpeaking) {
      if (audioRef.current) {
        audioRef.current.pause()
        audioRef.current = null
      }
      setIsSpeaking(false)
      return
    }

    try {
      setIsSpeaking(true)
      const resp = await fetch('/api/agent/audio/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: msg.content, voice: 'nova', speed: 1.0 }),
      })
      if (!resp.ok) throw new Error('TTS 请求失败')
      const blob = await resp.blob()
      const url = URL.createObjectURL(blob)
      const audio = new Audio(url)
      audioRef.current = audio
      audio.onended = () => {
        setIsSpeaking(false)
        URL.revokeObjectURL(url)
      }
      audio.onerror = () => {
        setIsSpeaking(false)
        message.error('音频播放失败')
      }
      await audio.play()
    } catch {
      setIsSpeaking(false)
      message.error('语音合成失败')
    }
  }

  const renderToolCall = (tc: any, i: number, globalIdx: number) => {
    const hasError = !!tc.error
    const hasResult = !!tc.result_summary
    const statusColor = hasError ? '#dc3545' : hasResult ? '#198754' : '#ffc107'
    const durationText = tc.duration_ms != null
      ? (tc.duration_ms >= 1000 ? `${(tc.duration_ms / 1000).toFixed(1)}s` : `${tc.duration_ms}ms`)
      : ''

    return (
      <div key={i} style={{ position: 'relative', paddingLeft: 28, paddingBottom: 8 }}>
        <div style={{
          position: 'absolute', left: 8, top: 0, bottom: 8,
          width: 2, background: hasError ? '#fecaca' : '#d0ebff',
        }} />
        <div style={{
          position: 'absolute', left: 3, top: 4,
          width: 12, height: 12, borderRadius: '50%',
          background: statusColor, border: '2px solid #fff',
          boxShadow: '0 0 0 1px ' + statusColor,
        }} />
        <div style={{
          background: '#fff', borderRadius: 8, padding: '10px 12px',
          border: `1px solid ${hasError ? '#fecaca' : '#dee2e6'}`,
        }}>
          <div
            style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
            onClick={() => toggleToolExpand(globalIdx)}
          >
            <Text style={{ fontSize: 12, color: '#868e96', fontWeight: 600 }}>Step {globalIdx}</Text>
            <Text strong style={{ fontSize: 13, color: '#212529' }}>{tc.tool}</Text>
            <Tag color={hasError ? 'error' : 'success'} style={{ fontSize: 11, lineHeight: '18px', padding: '0 4px', margin: 0 }}>
              {hasError ? '失败' : '成功'}
            </Tag>
            {durationText && (
              <Text type="secondary" style={{ fontSize: 11, marginLeft: 'auto' }}>{durationText}</Text>
            )}
          </div>

          {expandedTools.has(globalIdx) && (
            <>
              <div style={{ marginTop: 8, fontSize: 12 }}>
                <Text type="secondary" style={{ fontSize: 11, fontWeight: 600 }}>调用参数:</Text>
                <code style={codeBlockStyle}>{JSON.stringify(tc.arguments, null, 2)}</code>
              </div>
              {hasResult && (
                <div style={{ marginTop: 8 }}>
                  <Text type="secondary" style={{ fontSize: 11, fontWeight: 600 }}>执行结果:</Text>
                  <div style={resultBlockStyle}>{tc.result_summary}</div>
                </div>
              )}
              {hasError && (
                <div style={{ marginTop: 8 }}>
                  <Text type="secondary" style={{ fontSize: 11, fontWeight: 600 }}>错误信息:</Text>
                  <div style={errorBlockStyle}>{tc.error}</div>
                </div>
              )}
            </>
          )}

          <div style={{ marginTop: 4, textAlign: 'right' }}>
            <Button type="link" size="small" style={{ fontSize: 11, padding: 0, height: 'auto', color: '#868e96' }}
              onClick={() => toggleToolExpand(globalIdx)}>
              {expandedTools.has(globalIdx) ? '收起详情' : '展开详情'}
            </Button>
          </div>
        </div>
      </div>
    )
  }

  const renderRoundsSection = () => {
    if (!hasRounds) return null
    let globalStepIdx = 0

    return (
      <div style={{ marginBottom: 10, background: '#f8f9fa', borderRadius: 10, padding: '12px 14px', border: '1px solid #e9ecef' }}>
        <Text style={{ fontSize: 12, color: '#495057', fontWeight: 600, marginBottom: 10, display: 'flex', alignItems: 'center', gap: 6 }}>
          <ThunderboltOutlined />
          推理过程 ({msg.rounds!.length} 轮)
        </Text>

        {msg.rounds!.map((round: RoundInfo, rIdx: number) => {
          const startIdx = globalStepIdx
          const roundTools = round.toolCalls || (round as any).tool_calls || []
          const roundToolCount = roundTools.length
          globalStepIdx += roundToolCount
          const llmText = round.llmTextContent || (round as any).llm_text_content || ''
          const llmRaw = round.llmRawResponse || (round as any).llm_raw_response

          return (
            <div key={rIdx} style={{ marginBottom: rIdx < msg.rounds!.length - 1 ? 16 : 0 }}>
              <div style={{
                display: 'flex', alignItems: 'center', gap: 8,
                marginBottom: 8, paddingBottom: 6,
                borderBottom: '1px solid #e9ecef',
              }}>
                <Tag color="blue" style={{ margin: 0, fontWeight: 600 }}>第 {round.round} 轮</Tag>
                {roundToolCount > 0 && (
                  <Text type="secondary" style={{ fontSize: 11 }}>{roundToolCount} 个工具调用</Text>
                )}
              </div>

              {llmText && (
                <div style={{ marginBottom: 8, padding: '8px 10px', background: '#fffbeb', borderRadius: 6, border: '1px solid #fde68a' }}>
                  <Text type="secondary" style={{ fontSize: 11, fontWeight: 600, display: 'block', marginBottom: 4 }}>LLM 推理:</Text>
                  <Text style={{ fontSize: 12, color: '#92400e', whiteSpace: 'pre-wrap' }}>{llmText}</Text>
                </div>
              )}

              {llmRaw && (
                <div style={{ marginBottom: 8 }}>
                  <Button
                    type="link" size="small"
                    style={{ fontSize: 11, padding: 0, height: 'auto', color: '#868e96' }}
                    icon={expandedRawResponses.has(round.round) ? <DownOutlined /> : <RightOutlined />}
                    onClick={() => toggleRawResponse(round.round)}
                  >
                    {expandedRawResponses.has(round.round) ? '收起' : '展开'} LLM 原始响应
                  </Button>
                  {expandedRawResponses.has(round.round) && (
                    <code style={{ ...codeBlockStyle, maxHeight: 200 }}>
                      {JSON.stringify(llmRaw, null, 2)}
                    </code>
                  )}
                </div>
              )}

              {roundTools.map((tc: any, tcIdx: number) => (
                renderToolCall(tc, tcIdx, startIdx + tcIdx)
              ))}

              {roundToolCount === 0 && !llmText && (
                <Text type="secondary" style={{ fontSize: 11, fontStyle: 'italic' }}>本轮无工具调用</Text>
              )}
            </div>
          )
        })}
      </div>
    )
  }

  const renderSystemPromptSection = () => {
    if (!hasSystemPrompt) return null

    return (
      <div style={{ marginBottom: 10, background: '#f0f9ff', borderRadius: 10, padding: '12px 14px', border: '1px solid #bae6fd' }}>
        <div
          style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
          onClick={() => setExpandedSystemPrompt(!expandedSystemPrompt)}
        >
          {expandedSystemPrompt ? <DownOutlined style={{ fontSize: 12, color: '#0284c7' }} /> : <RightOutlined style={{ fontSize: 12, color: '#0284c7' }} />}
          <FileTextOutlined style={{ fontSize: 13, color: '#0284c7' }} />
          <Text style={{ fontSize: 12, color: '#0284c7', fontWeight: 600 }}>System Prompt</Text>
          <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>
            {msg.systemPrompt!.length} 字符
          </Text>
        </div>
        {expandedSystemPrompt && (
          <div style={{ marginTop: 8 }}>
            <code style={{ ...codeBlockStyle, maxHeight: 400 }}>
              {msg.systemPrompt}
            </code>
          </div>
        )}
      </div>
    )
  }

  const renderFinalAnswerSection = () => {
    if (!hasMessagesContext && !msg.finalPromptType) return null

    return (
      <div style={{ marginBottom: 10, background: '#faf5ff', borderRadius: 10, padding: '12px 14px', border: '1px solid #e9d5ff' }}>
        <div
          style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
          onClick={() => setExpandedContext(!expandedContext)}
        >
          {expandedContext ? <DownOutlined style={{ fontSize: 12, color: '#7c3aed' }} /> : <RightOutlined style={{ fontSize: 12, color: '#7c3aed' }} />}
          <MessageOutlined style={{ fontSize: 13, color: '#7c3aed' }} />
          <Text style={{ fontSize: 12, color: '#7c3aed', fontWeight: 600 }}>最终回答</Text>
          {msg.finalPromptType && (
            <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>
              {msg.finalPromptType}
            </Text>
          )}
        </div>
        {expandedContext && (
          <div style={{ marginTop: 8 }}>
            {msg.forcePrompt && (
              <div style={{ marginBottom: 8, padding: '6px 8px', background: '#fef3c7', borderRadius: 4, border: '1px solid #fde68a' }}>
                <Text type="secondary" style={{ fontSize: 11, fontWeight: 600 }}>系统追加提示词:</Text>
                <Text style={{ fontSize: 11, color: '#92400e', display: 'block', marginTop: 2 }}>{msg.forcePrompt}</Text>
              </div>
            )}
            {hasMessagesContext && (
              <>
                <Text type="secondary" style={{ fontSize: 11, fontWeight: 600, display: 'block', marginBottom: 4 }}>
                  完整对话消息上下文 ({msg.messagesContext!.length} 条):
                </Text>
                {msg.messagesContext!.map((ctx: ContextMessage, idx: number) => (
                  <div key={idx} style={{
                    marginBottom: 4, padding: '6px 8px',
                    background: '#fff', borderRadius: 4,
                    border: '1px solid #e9d5ff',
                  }}>
                    <Text style={{ fontSize: 11, fontWeight: 600, color: '#7c3aed' }}>
                      [{ctx.index}] {ctx.role}
                    </Text>
                    <div style={{
                      marginTop: 2, fontSize: 11, fontFamily: 'monospace',
                      whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                      color: '#3f3f46', maxHeight: 100, overflow: 'auto',
                    }}>
                      {ctx.content.length > 200 ? ctx.content.slice(0, 200) + '...' : ctx.content}
                    </div>
                    {ctx.toolCalls && ctx.toolCalls.length > 0 && (
                      <div style={{ marginTop: 2 }}>
                        {ctx.toolCalls.map((tc: any, tcIdx: number) => (
                          <Tag key={tcIdx} color="purple" style={{ fontSize: 10, margin: 1 }}>
                            {tc.tool_name}
                          </Tag>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="message-enter" style={{
      display: 'flex',
      justifyContent: isUser ? 'flex-end' : 'flex-start',
      alignItems: 'flex-start',
      padding: '4px 0',
      gap: 8,
    }}>
      {!isUser && (
        <Avatar
          style={{ background: 'linear-gradient(135deg, #7c3aed, #a78bfa)', flexShrink: 0, fontSize: 12 }}
          size={32}
        >
          AI
        </Avatar>
      )}

      <div style={{ maxWidth: '78%', minWidth: 100 }}>
        <div style={{
          marginBottom: 4,
          paddingLeft: isUser ? 0 : 4,
          paddingRight: isUser ? 4 : 0,
          display: 'flex',
          justifyContent: isUser ? 'flex-end' : 'flex-start',
        }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {isUser ? '你' : 'AI 助手'}
          </Text>
        </div>

        <div style={{
          background: isUser
            ? 'linear-gradient(135deg, #6366f1, #818cf8)'
            : '#ffffff',
          color: isUser ? '#fff' : '#18181b',
          borderRadius: isUser ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
          padding: '12px 18px',
          boxShadow: isUser
            ? '0 2px 8px rgba(99, 102, 241, 0.3)'
            : '0 1px 3px rgba(0,0,0,0.08)',
          border: isUser ? 'none' : '1px solid #e4e4e7',
        }}>
          {!isUser && renderSystemPromptSection()}
          {!isUser && renderRoundsSection()}
          {!isUser && renderFinalAnswerSection()}

          <div className="markdown-body" style={{ fontSize: 14.5, lineHeight: 1.65 }}>
            {isUser ? (
              <>
                {msg.images && msg.images.length > 0 && (
                  <div style={{ marginBottom: 8, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {msg.images.map((img: string, idx: number) => (
                      <Image key={idx} src={img} style={{ maxWidth: 200, maxHeight: 200, borderRadius: 8 }} alt={`图片 ${idx + 1}`} />
                    ))}
                  </div>
                )}
                <span>{msg.content}</span>
              </>
            ) : msg.content === '' ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: 4, height: 24 }}>
                <span className="typing-dot" style={{ animationDelay: '0ms' }} />
                <span className="typing-dot" style={{ animationDelay: '150ms' }} />
                <span className="typing-dot" style={{ animationDelay: '300ms' }} />
                <style>{`
                  .typing-dot {
                    width: 6px; height: 6px; border-radius: 50%;
                    background: #a78bfa; display: inline-block;
                    animation: typingBounce 1.2s ease-in-out infinite;
                  }
                  @keyframes typingBounce {
                    0%, 60%, 100% { transform: translateY(0); opacity: 0.4; }
                    30% { transform: translateY(-6px); opacity: 1; }
                  }
                `}</style>
              </div>
            ) : (
              <ReactMarkdown
                components={{
                  code({ node, className, children, ...props }) {
                    const match = /language-(\w+)/.exec(className || '')
                    const codeStr = String(children).replace(/\n$/, '')
                    if (match) {
                      return (
                        <SyntaxHighlighter style={oneLight} language={match[1]} PreTag="div">
                          {codeStr}
                        </SyntaxHighlighter>
                      )
                    }
                    return <code className={className} {...props}>{children}</code>
                  },
                }}
              >
                {msg.content}
              </ReactMarkdown>
            )}
          </div>
        </div>

        {!isUser && msg.content && (
          <div style={{ paddingLeft: 4, marginTop: 4 }}>
            <Space size={4}>
              <Tooltip title="复制">
                <Button type="text" size="small" icon={<CopyOutlined />} onClick={handleCopy} />
              </Tooltip>
              <Tooltip title={isSpeaking ? '停止朗读' : '朗读'}>
                <Button type={isSpeaking ? 'primary' : 'text'} size="small" icon={<SoundOutlined />} onClick={handleTTS} />
              </Tooltip>
              <Tooltip title="有帮助">
                <Button type={feedback === 'up' ? 'primary' : 'text'} size="small" icon={<LikeOutlined />} onClick={() => handleFeedback('up')} />
              </Tooltip>
              <Tooltip title="没帮助">
                <Button type={feedback === 'down' ? 'primary' : 'text'} size="small" danger={feedback === 'down'} icon={<DislikeOutlined />} onClick={() => handleFeedback('down')} />
              </Tooltip>
            </Space>
          </div>
        )}

        <div style={{
          paddingLeft: isUser ? 0 : 8,
          paddingRight: isUser ? 8 : 0,
          marginTop: 2,
          display: 'flex',
          justifyContent: isUser ? 'flex-end' : 'flex-start',
        }}>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {new Date(msg.timestamp).toLocaleTimeString()}
          </Text>
        </div>
      </div>

      {isUser && (
        <Avatar style={{ background: '#3b82f6', flexShrink: 0, fontSize: 14 }} size={32}>U</Avatar>
      )}
    </div>
  )
}
