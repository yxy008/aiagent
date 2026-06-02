import { useState, useRef, KeyboardEvent } from 'react'
import { Input, Button, Space, Tooltip, Tag, theme, Image, message } from 'antd'
import { SendOutlined, ClearOutlined, PictureOutlined, AudioOutlined, CloseCircleOutlined, DeleteOutlined } from '@ant-design/icons'

const { useToken } = theme

interface Props {
  onSend: (message: string, images?: string[]) => void
  onClear: () => void
  isLoading: boolean
  showHints?: boolean
}

const quickHints = [
  { label: '今日天气', text: '帮我查一下北京今天的天气' },
  { label: '数学计算', text: '计算 sqrt(144) + 2^10 的结果' },
  { label: '网络搜索', text: '搜索最新的 AI Agent 技术进展' },
  { label: '股票查询', text: '查询苹果公司(AAPL)的股票行情' },
]

const SUPPORTED_IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp']
const MAX_IMAGE_SIZE = 20 * 1024 * 1024

export default function ChatInput({ onSend, onClear, isLoading, showHints }: Props) {
  const [value, setValue] = useState('')
  const [selectedImages, setSelectedImages] = useState<string[]>([])
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const inputRef = useRef<any>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const { token: themeToken } = useToken()

  const handleSend = () => {
    const trimmed = value.trim()
    if ((!trimmed && selectedImages.length === 0) || isLoading) return
    onSend(trimmed, selectedImages.length > 0 ? selectedImages : undefined)
    setValue('')
    setSelectedImages([])
    inputRef.current?.focus()
  }

  const handleKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const handleHintClick = (text: string) => {
    setValue(text)
    inputRef.current?.focus()
  }

  const handleImageSelect = () => {
    fileInputRef.current?.click()
  }

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files
    if (!files) return

    for (const file of Array.from(files)) {
      if (!SUPPORTED_IMAGE_TYPES.includes(file.type)) {
        message.error(`不支持的图片格式: ${file.type}`)
        continue
      }
      if (file.size > MAX_IMAGE_SIZE) {
        message.error(`图片大小超过限制（最大 20MB）: ${file.name}`)
        continue
      }

      const reader = new FileReader()
      reader.onload = (ev) => {
        const dataUrl = ev.target?.result as string
        setSelectedImages((prev) => [...prev, dataUrl])
      }
      reader.readAsDataURL(file)
    }

    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const handleRemoveImage = (index: number) => {
    setSelectedImages((prev) => prev.filter((_, i) => i !== index))
  }

  const handleToggleRecording = async () => {
    if (isRecording) {
      mediaRecorderRef.current?.stop()
      setIsRecording(false)
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mediaRecorder = new MediaRecorder(stream, { mimeType: 'audio/webm' })
      mediaRecorderRef.current = mediaRecorder
      audioChunksRef.current = []

      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data)
        }
      }

      mediaRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        const blob = new Blob(audioChunksRef.current, { type: 'audio/webm' })

        setIsTranscribing(true)
        try {
          const formData = new FormData()
          formData.append('file', blob, 'recording.webm')

          const resp = await fetch('/api/agent/audio/transcribe/upload', {
            method: 'POST',
            body: formData,
          })
          const data = await resp.json()
          if (data.text) {
            setValue((prev) => prev ? prev + ' ' + data.text : data.text)
          }
        } catch {
          message.error('语音识别失败')
        } finally {
          setIsTranscribing(false)
        }
      }

      mediaRecorder.start()
      setIsRecording(true)
    } catch {
      message.error('无法访问麦克风')
    }
  }

  return (
    <div style={{
      padding: '16px 24px',
      background: themeToken.colorBgContainer,
      borderTop: `1px solid ${themeToken.colorBorderSecondary}`,
    }}>
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/gif,image/webp"
        multiple
        style={{ display: 'none' }}
        onChange={handleFileChange}
      />

      {selectedImages.length > 0 && (
        <div style={{
          maxWidth: 800,
          margin: '0 auto 12px',
          display: 'flex',
          gap: 8,
          flexWrap: 'wrap',
        }}>
          {selectedImages.map((img, idx) => (
            <div key={idx} style={{ position: 'relative', display: 'inline-block' }}>
              <Image
                src={img}
                width={80}
                height={80}
                style={{ borderRadius: 8, objectFit: 'cover' }}
                preview={{ mask: '预览' }}
              />
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                onClick={() => handleRemoveImage(idx)}
                style={{
                  position: 'absolute',
                  top: -4,
                  right: -4,
                  minWidth: 20,
                  width: 20,
                  height: 20,
                  padding: 0,
                  borderRadius: '50%',
                  background: themeToken.colorBgMask,
                }}
              />
            </div>
          ))}
        </div>
      )}

      {showHints && (
        <div style={{
          maxWidth: 800,
          margin: '0 auto 12px',
          display: 'flex',
          flexWrap: 'wrap',
          gap: 8,
        }}>
          {quickHints.map((hint) => (
            <Tag
              key={hint.label}
              color="processing"
              style={{ cursor: 'pointer' }}
              onClick={() => handleHintClick(hint.text)}
            >
              {hint.label}
            </Tag>
          ))}
        </div>
      )}

      <div style={{
        maxWidth: 800,
        margin: '0 auto',
        display: 'flex',
        gap: 8,
        alignItems: 'flex-end',
      }}>
        <Tooltip title="上传图片">
          <Button
            icon={<PictureOutlined />}
            onClick={handleImageSelect}
            disabled={isLoading}
          />
        </Tooltip>
        <Tooltip title={isRecording ? '停止录音' : '语音输入'}>
          <Button
            icon={<AudioOutlined />}
            onClick={handleToggleRecording}
            loading={isTranscribing}
            danger={isRecording}
            style={isRecording ? { animation: 'pulse 1s infinite' } : undefined}
          />
        </Tooltip>
        <Input.TextArea
          ref={inputRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={isRecording ? '录音中... 点击麦克风停止' : '输入消息... (回车发送，Shift+回车换行)'}
          autoSize={{ minRows: 3, maxRows: 8 }}
          disabled={isLoading || isTranscribing}
          style={{ flex: 1, borderRadius: 12 }}
        />
        <Space>
          <Tooltip title="清空对话">
            <Button icon={<ClearOutlined />} onClick={onClear} disabled={isLoading} />
          </Tooltip>
          <Button
            type="primary"
            icon={<SendOutlined />}
            onClick={handleSend}
            loading={isLoading}
            disabled={isRecording}
            style={{ borderRadius: 12 }}
          >
            发送
          </Button>
        </Space>
      </div>
    </div>
  )
}
