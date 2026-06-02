import { useState, useEffect } from 'react'
import { Card, Typography, Table, Tag, Statistic, Row, Col, Spin, Button, Space, Descriptions, Badge } from 'antd'
import { ReloadOutlined, DollarOutlined, FileTextOutlined, SafetyCertificateOutlined, BarChartOutlined } from '@ant-design/icons'
import { getCostStats, getAuditLogs, getSafetyStatus } from '../utils/api'

const { Title, Text } = Typography

const guardNameMap: Record<string, string> = {
  prompt_injection: 'Prompt 注入检测',
  pii_scanner: 'PII 敏感信息扫描',
  keyword_blocklist: '关键词黑名单',
  prompt_leak: 'Prompt 泄露检测',
  toxicity: '毒性检测',
  hallucinated_pii: '虚假 PII 检测',
}

const actionColorMap: Record<string, string> = {
  block: 'red',
  warn: 'orange',
  redact: 'blue',
  log_only: 'default',
}

const actionTextMap: Record<string, string> = {
  block: '阻止',
  warn: '警告',
  redact: '脱敏',
  log_only: '仅记录',
}

export default function ObservabilityPage() {
  const [costs, setCosts] = useState<any>(null)
  const [auditLogs, setAuditLogs] = useState<any[]>([])
  const [safetyStatus, setSafetyStatus] = useState<any>(null)
  const [loading, setLoading] = useState(true)

  const fetchData = () => {
    setLoading(true)
    Promise.all([
      getCostStats().catch(() => null),
      getAuditLogs(50, 0).catch(() => ({ logs: [] })),
      getSafetyStatus().catch(() => null),
    ]).then(([c, a, s]) => {
      setCosts(c)
      setAuditLogs(a?.logs ?? [])
      setSafetyStatus(s)
      setLoading(false)
    }).catch(() => setLoading(false))
  }

  useEffect(() => { fetchData() }, [])

  if (loading) {
    return <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" /></div>
  }

  return (
    <div style={{ padding: 24, maxWidth: 1200, margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <Title level={4} style={{ marginBottom: 0 }}>可观测性仪表盘</Title>
        <Button icon={<ReloadOutlined />} onClick={fetchData}>刷新</Button>
      </div>

      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic
              title="总费用"
              value={costs?.total_cost_usd ?? 0}
              prefix={<DollarOutlined />}
              suffix="USD"
              precision={4}
            />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic
              title="输入 Token"
              value={costs?.total_input_tokens ?? 0}
              prefix={<BarChartOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic
              title="输出 Token"
              value={costs?.total_output_tokens ?? 0}
              prefix={<BarChartOutlined />}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col span={24}>
          <Card title={<Space><SafetyCertificateOutlined />安全护栏状态</Space>}>
            {safetyStatus?.enabled ? (
              <div>
                <Descriptions column={1} size="small" bordered>
                  <Descriptions.Item label="状态">
                    <Badge status="success" text="已启用" />
                  </Descriptions.Item>
                </Descriptions>
                <div style={{ marginTop: 16 }}>
                  <Text strong>输入守卫</Text>
                  <div style={{ marginTop: 8, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {safetyStatus.input_guards?.map((g: any) => (
                      <Tag key={g.name} color={actionColorMap[g.action] || 'default'}>
                        {guardNameMap[g.name] || g.name} ({actionTextMap[g.action] || g.action})
                      </Tag>
                    ))}
                    {(!safetyStatus.input_guards || safetyStatus.input_guards.length === 0) && (
                      <Text type="secondary">无</Text>
                    )}
                  </div>
                </div>
                <div style={{ marginTop: 16 }}>
                  <Text strong>输出守卫</Text>
                  <div style={{ marginTop: 8, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {safetyStatus.output_guards?.map((g: any) => (
                      <Tag key={g.name} color={actionColorMap[g.action] || 'default'}>
                        {guardNameMap[g.name] || g.name} ({actionTextMap[g.action] || g.action})
                      </Tag>
                    ))}
                    {(!safetyStatus.output_guards || safetyStatus.output_guards.length === 0) && (
                      <Text type="secondary">无</Text>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <Alert
                type="info"
                message="安全护栏未启用"
                description="在 config/default.yaml 中设置 safety.input_guard.enabled=true 或 safety.output_guard.enabled=true 启用安全护栏。"
                showIcon
              />
            )}
          </Card>
        </Col>
      </Row>

      <Card
        title={<Space><FileTextOutlined />审计日志</Space>}
        extra={<Text type="secondary">最近 {auditLogs.length} 条</Text>}
      >
        {auditLogs.length > 0 ? (
          <Table
            dataSource={auditLogs.map((l, i) => ({ ...l, key: i }))}
            columns={[
              { title: '时间', dataIndex: 'timestamp', key: 'timestamp', width: 180, render: (v: string) => v ? new Date(v).toLocaleString() : '-' },
              { title: '事件', dataIndex: 'event_type', key: 'event_type', render: (v: string) => <Tag>{v}</Tag> },
              { title: '详情', dataIndex: 'details', key: 'details', ellipsis: true, render: (v: any) => JSON.stringify(v).slice(0, 100) },
            ]}
            pagination={{ pageSize: 10 }}
            size="small"
          />
        ) : (
          <Text type="secondary">暂无审计日志</Text>
        )}
      </Card>
    </div>
  )
}

function Alert({ type, message, description, showIcon }: { type: string; message: string; description: string; showIcon?: boolean }) {
  const colorMap: Record<string, string> = { info: '#1890ff', warning: '#faad14', error: '#ff4d4f', success: '#52c41a' }
  return (
    <div style={{ padding: '12px 16px', borderRadius: 8, background: colorMap[type] + '10', border: `1px solid ${colorMap[type]}30` }}>
      <div style={{ fontWeight: 600, color: colorMap[type], marginBottom: 4 }}>{message}</div>
      <div style={{ color: '#666', fontSize: 13 }}>{description}</div>
    </div>
  )
}
