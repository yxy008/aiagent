import { useState, useEffect } from 'react'
import { Card, Typography, Button, Form, Input, Divider, Alert, Space, message } from 'antd'
import { GithubOutlined, GoogleOutlined, LoginOutlined } from '@ant-design/icons'

const { Title, Text } = Typography

export default function AuthPage() {
  const [loading, setLoading] = useState(false)
  const [authConfig, setAuthConfig] = useState<any>(null)

  useEffect(() => {
    fetch('/api/admin/config')
      .then((r) => r.json())
      .then((data) => setAuthConfig(data?.auth))
      .catch(() => {})
  }, [])

  const handleOAuthLogin = async (provider: string) => {
    setLoading(true)
    try {
      const resp = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, redirect_uri: window.location.origin + '/auth/callback' }),
      })
      const data = await resp.json()
      if (data.authorization_url) {
        window.location.href = data.authorization_url
      } else {
        message.error('登录失败')
      }
    } catch {
      message.error('登录请求失败')
    } finally {
      setLoading(false)
    }
  }

  const providers = []
  if (authConfig?.github?.enabled) providers.push({ key: 'github', label: 'GitHub', icon: <GithubOutlined /> })
  if (authConfig?.google?.enabled) providers.push({ key: 'google', label: 'Google', icon: <GoogleOutlined /> })
  if (authConfig?.oidc?.enabled) providers.push({ key: 'oidc', label: '企业 SSO', icon: <LoginOutlined /> })

  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
    }}>
      <Card style={{ width: 420, borderRadius: 16, boxShadow: '0 8px 32px rgba(0,0,0,0.12)' }}>
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <Title level={3} style={{ marginBottom: 8 }}>AI 智能体平台</Title>
          <Text type="secondary">企业级智能体管理平台</Text>
        </div>

        {providers.length > 0 ? (
          <Space direction="vertical" style={{ width: '100%' }} size={12}>
            {providers.map((p) => (
              <Button
                key={p.key}
                block
                size="large"
                icon={p.icon}
                loading={loading}
                onClick={() => handleOAuthLogin(p.key)}
                style={{ borderRadius: 8, height: 48 }}
              >
                通过 {p.label} 登录
              </Button>
            ))}
          </Space>
        ) : (
          <Alert
            type="info"
            message="认证未启用"
            description="当前系统未启用认证功能，可直接访问所有页面。如需启用，请在 config/default.yaml 中配置 auth 选项。"
            showIcon
          />
        )}

        <Divider style={{ margin: '24px 0' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>安全登录</Text>
        </Divider>

        <div style={{ textAlign: 'center' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            登录即表示您同意平台使用条款和隐私政策
          </Text>
        </div>
      </Card>
    </div>
  )
}
