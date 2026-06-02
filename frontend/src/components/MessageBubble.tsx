import { useState, useRef } from 'react'
import { Typography, Button, Space, Tooltip, message, Avatar, Tag, Image } from 'antd'
import { LikeOutlined, DislikeOutlined, CopyOutlined, ToolOutlined, CheckCircleOutlined, CloseCircleOutlined, ClockCircleOutlined, SoundOutlined } from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism'
import type { Message } from '../utils/store'
import { submitFeedback } from '../utils/api'

const { Text } = Typography

interface Props {
  msg: Message
}

export default function MessageBubble({ msg }: Props) {
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(null)
  const [expandedTools, setExpandedTools] = useState<Set<number>>(new Set())
  const [isSpeaking, setIsSpeaking] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const isUser = msg.role === 'user'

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
      if (next.has(index)) {
        next.delete(index)
      } else {
        next.add(index)
      }
      return next
    })
  }

  const getArgsSummary = (args: Record<string, unknown>): string => {
    const str = JSON.stringify(args)
    return str.length > 50 ? str.slice(0, 50) + '...' : str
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

      <div style={{
        maxWidth: '78%',
        minWidth: 100,
      }}>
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
          {msg.toolCalls && msg.toolCalls.length > 0 && (
            <div style={{
              marginBottom: 10,
              background: '#f4f4f5',
              borderRadius: 8,
              padding: '10px 12px',
            }}>
              <Text style={{ fontSize: 12, color: '#71717a', fontWeight: 600, marginBottom: 8, display: 'block' }}>
                <ToolOutlined style={{ marginRight: 4 }} />
                工具调用链路 ({msg.toolCalls.length} 步)
              </Text>
              {msg.toolCalls.map((tc, i) => {
                const hasError = !!tc.error
                const hasResult = !!tc.result_summary
                const statusColor = hasError ? '#ef4444' : hasResult ? '#22c55e' : '#f59e0b'
                const StatusIcon = hasError ? CloseCircleOutlined : hasResult ? CheckCircleOutlined : ClockCircleOutlined
                const durationText = tc.duration_ms != null
                  ? (tc.duration_ms >= 1000 ? `${(tc.duration_ms / 1000).toFixed(1)}s` : `${tc.duration_ms}ms`)
                  : ''
                return (
                  <div
                    key={i}
                    style={{
                      background: '#fff',
                      borderRadius: 6,
                      padding: '8px 10px',
                      marginBottom: i < msg.toolCalls!.length - 1 ? 8 : 0,
                      border: `1px solid ${hasError ? '#fecaca' : '#e4e4e7'}`,
                    }}
                  >
                    <div
                      style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
                      onClick={() => toggleToolExpand(i)}
                    >
                      <StatusIcon style={{ color: statusColor, fontSize: 14 }} />
                      <Text strong style={{ fontSize: 13 }}>{tc.tool}</Text>
                      <Tag color={hasError ? 'error' : 'success'} style={{ fontSize: 11, lineHeight: '18px', padding: '0 4px', margin: 0 }}>
                        {hasError ? '失败' : '成功'}
                      </Tag>
                      {tc.iteration !== undefined && (
                        <Text type="secondary" style={{ fontSize: 11 }}>第{tc.iteration}轮</Text>
                      )}
                      {durationText && (
                        <Text type="secondary" style={{ fontSize: 11, marginLeft: 'auto' }}>{durationText}</Text>
                      )}
                    </div>

                    {expandedTools.has(i) && (
                      <>
                        <div style={{ marginTop: 6, fontSize: 12, color: '#71717a' }}>
                          <Text type="secondary" style={{ fontSize: 11 }}>参数:</Text>
                          <code style={{
                            display: 'block',
                            marginTop: 2,
                            padding: '4px 6px',
                            background: '#f9f9fb',
                            borderRadius: 4,
                            fontSize: 11,
                            fontFamily: 'monospace',
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-all',
                            color: '#3f3f46',
                            maxHeight: 200,
                            overflow: 'auto',
                          }}>
                            {JSON.stringify(tc.arguments, null, 2)}
                          </code>
                        </div>

                        {hasResult && (
                          <div style={{ marginTop: 6 }}>
                            <Text type="secondary" style={{ fontSize: 11 }}>执行结果:</Text>
                            <div style={{
                              marginTop: 2,
                              padding: '6px 8px',
                              background: '#f0fdf4',
                              borderRadius: 4,
                              fontSize: 11,
                              fontFamily: 'monospace',
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-all',
                              color: '#166534',
                              border: '1px solid #bbf7d0',
                              maxHeight: 200,
                              overflow: 'auto',
                            }}>
                              {tc.result_summary}
                            </div>
                          </div>
                        )}

                        {hasError && (
                          <div style={{ marginTop: 6 }}>
                            <Text type="secondary" style={{ fontSize: 11 }}>错误信息:</Text>
                            <div style={{
                              marginTop: 2,
                              padding: '6px 8px',
                              background: '#fef2f2',
                              borderRadius: 4,
                              fontSize: 11,
                              fontFamily: 'monospace',
                              whiteSpace: 'pre-wrap',
                              wordBreak: 'break-all',
                              color: '#991b1b',
                              border: '1px solid #fecaca',
                            }}>
                              {tc.error}
                            </div>
                          </div>
                        )}
                      </>
                    )}

                    <div style={{ marginTop: 4, textAlign: 'right' }}>
                      <Button
                        type="link"
                        size="small"
                        style={{ fontSize: 11, padding: 0, height: 'auto' }}
                        onClick={() => toggleToolExpand(i)}
                      >
                        {expandedTools.has(i) ? '收起' : '展开详情'}
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          <div className="markdown-body" style={{
            fontSize: 14.5,
            lineHeight: 1.65,
          }}>
            {isUser ? (
              <>
                {msg.images && msg.images.length > 0 && (
                  <div style={{ marginBottom: 8, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {msg.images.map((img: string, idx: number) => (
                      <Image
                        key={idx}
                        src={img}
                        style={{ maxWidth: 200, maxHeight: 200, borderRadius: 8 }}
                        alt={`图片 ${idx + 1}`}
                      />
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
                    width: 6px;
                    height: 6px;
                    border-radius: 50%;
                    background: #a78bfa;
                    display: inline-block;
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
                        <SyntaxHighlighter
                          style={oneLight}
                          language={match[1]}
                          PreTag="div"
                        >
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
                <Button
                  type={isSpeaking ? 'primary' : 'text'}
                  size="small"
                  icon={<SoundOutlined />}
                  onClick={handleTTS}
                />
              </Tooltip>
              <Tooltip title="有帮助">
                <Button
                  type={feedback === 'up' ? 'primary' : 'text'}
                  size="small"
                  icon={<LikeOutlined />}
                  onClick={() => handleFeedback('up')}
                />
              </Tooltip>
              <Tooltip title="没帮助">
                <Button
                  type={feedback === 'down' ? 'primary' : 'text'}
                  size="small"
                  danger={feedback === 'down'}
                  icon={<DislikeOutlined />}
                  onClick={() => handleFeedback('down')}
                />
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
        <Avatar
          style={{ background: '#3b82f6', flexShrink: 0, fontSize: 14 }}
          size={32}
        >
          U
        </Avatar>
      )}
    </div>
  )
}
