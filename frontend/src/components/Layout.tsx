import { useState, useEffect } from 'react'
import { Outlet, useNavigate, useLocation } from 'react-router-dom'
import { Layout, Menu, Button, Typography, Avatar, Badge, Tag, Divider, message, theme } from 'antd'
import { getSessions, deleteSession, updateSessionTitle, getAdminHealth } from '../utils/api'
import { useChatStore } from '../utils/store'
import {
  MessageOutlined,
  SettingOutlined,
  DashboardOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  QuestionCircleOutlined,
  HistoryOutlined,
  DeleteOutlined,
  PlusOutlined,
  EyeOutlined,
  EditOutlined,
} from '@ant-design/icons'

const { Sider, Content, Header } = Layout
const { Text } = Typography
const { useToken } = theme

const menuItems = [
  { key: '/chat', icon: <MessageOutlined />, label: '智能对话' },
  { key: '/admin', icon: <DashboardOutlined />, label: '管理面板' },
  { key: '/observability', icon: <EyeOutlined />, label: '可观测性' },
  { key: '/settings', icon: <SettingOutlined />, label: '系统设置' },
]

interface ChatSession {
  session_id: string
  title?: string
  created_at: string
  status: string
  message_count: number
}

export default function MainLayout() {
  const [collapsed, setCollapsed] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [modelName, setModelName] = useState<string>('')
  const [apiConnected, setApiConnected] = useState(false)
  const { token: themeToken } = useToken()
  const clearMessages = useChatStore((s) => s.clearMessages)
  // 重命名相关状态
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingTitle, setEditingTitle] = useState('')

  const selectedKey = '/' + location.pathname.split('/')[1]

  const fetchSessions = () => {
    getSessions()
      .then((res) => {
        const list = res?.sessions ?? []
        setSessions(list.slice(0, 10))
      })
      .catch(() => {
        setSessions([])
      })
  }

  useEffect(() => {
    const interval = setInterval(fetchSessions, 5000)
    return () => clearInterval(interval)
  }, [])

  const handleDeleteSession = async (e: React.MouseEvent, sessionId: string) => {
    e.stopPropagation()
    try {
      await deleteSession(sessionId)
      fetchSessions()
    } catch {
      message.error('删除会话失败')
    }
  }

  useEffect(() => {
    fetchSessions()

    const model = localStorage.getItem('model')
    if (model) {
      setModelName(model)
    }

    getAdminHealth()
      .then((h) => {
        setApiConnected(h?.status === 'ok')
        if (h?.model) setModelName(h.model)
      })
      .catch(() => setApiConnected(false))
  }, [])

  return (
    <Layout style={{ height: '100vh' }}>
      <Sider
        trigger={null}
        collapsible
        collapsed={collapsed}
        width={240}
        style={{
          background: 'linear-gradient(180deg, #1e1b4b 0%, #312e81 100%)',
          borderRight: 'none',
        }}
      >
        {/* Logo */}
        <div style={{
          padding: collapsed ? '20px 12px' : '20px 24px',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
        }}>
          <Avatar
            size={36}
            style={{ background: 'linear-gradient(135deg, #818cf8, #6366f1)', flexShrink: 0 }}
          >
            AI
          </Avatar>
          {!collapsed && (
            <div>
              <Text strong style={{ color: '#fff', fontSize: 16, display: 'block' }}>
                AI 智能体
              </Text>
              <Text style={{ color: 'rgba(255,255,255,0.5)', fontSize: 11 }}>
                企业级平台
              </Text>
            </div>
          )}
        </div>

        {/* Logo 下方分隔线 */}
        <Divider style={{ margin: '0 16px', borderColor: 'rgba(255,255,255,0.1)' }} />

        {/* Nav */}
        <Menu
          mode="inline"
          selectedKeys={[selectedKey]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
          style={{
            background: 'transparent',
            borderRight: 'none',
            marginTop: 8,
          }}
          theme="dark"
        />

        {/* 会话历史 */}
        {!collapsed && (
          <div style={{
            position: 'absolute',
            bottom: 60,
            left: 0,
            right: 0,
            padding: '0 16px',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <Text style={{ color: 'rgba(255,255,255,0.5)', fontSize: 12 }}>
                <HistoryOutlined style={{ marginRight: 4 }} />
                会话历史
              </Text>
              <Button
                type="text"
                size="small"
                icon={<PlusOutlined />}
                style={{ color: 'rgba(255,255,255,0.5)', fontSize: 12, padding: '0 4px', height: 'auto' }}
                onClick={() => {
                  clearMessages()
                  navigate('/chat')
                }}
              >
                新建对话
              </Button>
            </div>
            {sessions.length > 0 && (
              <div style={{ maxHeight: 180, overflowY: 'auto' }}>
                {sessions.map((session) => (
                  <div
                    key={session.session_id}
                    onClick={() => {
                      if (editingId !== session.session_id) {
                        navigate(`/chat?session_id=${session.session_id}`)
                      }
                    }}
                    style={{
                      padding: '6px 8px',
                      borderRadius: 6,
                      cursor: 'pointer',
                      color: 'rgba(255,255,255,0.7)',
                      fontSize: 12,
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      transition: 'background 0.2s',
                      marginBottom: 2,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                    }}
                    onMouseEnter={(e) => {
                      (e.currentTarget as HTMLDivElement).style.background = 'rgba(255,255,255,0.1)'
                    }}
                    onMouseLeave={(e) => {
                      (e.currentTarget as HTMLDivElement).style.background = 'transparent'
                    }}
                  >
                    {editingId === session.session_id ? (
                      <input
                        autoFocus
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onBlur={async () => {
                          if (editingTitle.trim() && editingTitle.trim() !== (session.title || '未命名对话')) {
                            try {
                              await updateSessionTitle(session.session_id, editingTitle.trim())
                              setSessions((prev) =>
                                prev.map((s) =>
                                  s.session_id === session.session_id ? { ...s, title: editingTitle.trim() } : s
                                )
                              )
                            } catch { /* 忽略重命名失败 */ }
                          }
                          setEditingId(null)
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
                          if (e.key === 'Escape') { setEditingId(null) }
                        }}
                        style={{
                          flex: 1,
                          background: 'rgba(255,255,255,0.15)',
                          border: '1px solid rgba(255,255,255,0.3)',
                          borderRadius: 4,
                          color: '#fff',
                          fontSize: 12,
                          padding: '2px 6px',
                          outline: 'none',
                        }}
                      />
                    ) : (
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', flex: 1 }}>
                        {session.title || '未命名对话'}
                      </span>
                    )}
                    <span style={{ display: 'flex', gap: 4, marginLeft: 8, flexShrink: 0 }}>
                      {editingId !== session.session_id && (
                        <EditOutlined
                          style={{ color: 'rgba(255,255,255,0.4)', fontSize: 11 }}
                          onClick={(e) => {
                            e.stopPropagation()
                            setEditingId(session.session_id)
                            setEditingTitle(session.title || '未命名对话')
                          }}
                        />
                      )}
                      <DeleteOutlined
                        style={{ color: 'rgba(255,255,255,0.4)', fontSize: 11 }}
                        onClick={(e) => handleDeleteSession(e, session.session_id)}
                      />
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Footer */}
        <div style={{
          position: 'absolute',
          bottom: 20,
          left: 0,
          right: 0,
          padding: '0 16px',
          textAlign: 'center',
        }}>
          <Text style={{ color: 'rgba(255,255,255,0.3)', fontSize: 11 }}>
            v2.0.0
          </Text>
        </div>
      </Sider>

      <Layout>
        <Header style={{
          background: themeToken.colorBgContainer,
          padding: '0 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          borderBottom: `1px solid ${themeToken.colorBorderSecondary}`,
          height: 56,
          lineHeight: '56px',
        }}>
          <Button
            type="text"
            icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={() => setCollapsed(!collapsed)}
          />

          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <Badge status={apiConnected ? "processing" : "error"} text={apiConnected ? "API 已连接" : "API 未连接"} />
            {modelName && <Tag color="blue">{modelName}</Tag>}
            <Avatar
              size={32}
              icon={<QuestionCircleOutlined />}
              style={{ cursor: 'pointer' }}
              onClick={() => message.info('请联系管理员获取帮助')}
            />
          </div>
        </Header>

        <Content style={{
          background: themeToken.colorBgLayout,
          overflow: 'auto',
        }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
