import { Card, Form, Input, InputNumber, Switch, Button, Typography, Divider, message, Spin, Tag, Badge, Space } from 'antd'
import { useSettingsStore } from '../utils/store'
import { useEffect, useState } from 'react'
import { getToolConfig, updateToolConfig, getMCPServers } from '../utils/api'
import type { ToolConfigItem, MCPServer } from '../utils/api'

const { Title, Text } = Typography

function groupByCategory(tools: ToolConfigItem[]): Record<string, ToolConfigItem[]> {
  const groups: Record<string, ToolConfigItem[]> = {}
  tools.forEach((tool) => {
    const cat = tool.category_zh || '其他'
    if (!groups[cat]) groups[cat] = []
    groups[cat].push(tool)
  })
  return groups
}

export default function SettingsPage() {
  const {
    apiBaseUrl, model, maxIterations, darkMode,
    setApiBaseUrl, setModel, setMaxIterations, toggleDarkMode,
  } = useSettingsStore()

  const [form] = Form.useForm()
  const [toolConfigs, setToolConfigs] = useState<ToolConfigItem[]>([])
  const [toolsLoading, setToolsLoading] = useState(true)
  const [toggling, setToggling] = useState<string | null>(null)
  const [streamMode, setStreamMode] = useState(() => localStorage.getItem('stream_mode') !== 'false')
  const [requestTimeout, setRequestTimeout] = useState(() => Number(localStorage.getItem('request_timeout') || '120'))
  const [mcpServers, setMcpServers] = useState<MCPServer[]>([])

  useEffect(() => {
    form.setFieldsValue({ apiBaseUrl, model, maxIterations, darkMode })
  }, [apiBaseUrl, model, maxIterations, darkMode, form])

  useEffect(() => {
    getToolConfig()
      .then((res) => {
        setToolConfigs(res?.tools ?? [])
      })
      .catch(() => {
        setToolConfigs([])
      })
      .finally(() => {
        setToolsLoading(false)
      })
    getMCPServers()
      .then((res) => {
        setMcpServers(res?.servers ?? [])
      })
      .catch(() => {
        setMcpServers([])
      })
  }, [])

  const handleSave = (values: any) => {
    setApiBaseUrl(values.apiBaseUrl)
    setModel(values.model)
    setMaxIterations(values.maxIterations)
    if (values.darkMode !== darkMode) toggleDarkMode()
    localStorage.setItem('stream_mode', String(streamMode))
    localStorage.setItem('request_timeout', String(requestTimeout))
    message.success('设置已保存')
  }

  const handleToggleTool = async (toolName: string, enabled: boolean) => {
    setToggling(toolName)
    try {
      await updateToolConfig({ [toolName]: enabled })
      setToolConfigs((prev) =>
        prev.map((t) => (t.name === toolName ? { ...t, enabled } : t)),
      )
      message.success(`${toolName} 已${enabled ? '启用' : '禁用'}`)
    } catch {
      message.error('操作失败')
    } finally {
      setToggling(null)
    }
  }

  return (
    <div style={{ padding: 24, maxWidth: 640, margin: '0 auto' }}>
      <Title level={4} style={{ marginBottom: 24 }}>系统设置</Title>

      <Card title="API 配置" style={{ marginBottom: 16 }}>
        <Form
          form={form}
          layout="vertical"
          onFinish={handleSave}
          initialValues={{ apiBaseUrl, model, maxIterations, darkMode }}
        >
          <Form.Item
            label="后端 API 地址"
            name="apiBaseUrl"
            rules={[{ required: true, message: '请输入 API 地址' }]}
          >
            <Input placeholder="http://localhost:8000" />
          </Form.Item>

          <Form.Item
            label="模型"
            name="model"
            rules={[{ required: true, message: '请输入模型名称' }]}
          >
            <Input placeholder="gpt-4o" />
          </Form.Item>

          <Form.Item
            label="最大推理迭代次数"
            name="maxIterations"
            extra="Agent 推理循环的最大迭代次数"
          >
            <InputNumber min={1} max={50} style={{ width: '100%' }} />
          </Form.Item>

          <Divider />

          <Form.Item label="暗色模式" name="darkMode" valuePropName="checked">
            <Switch />
          </Form.Item>

          <Form.Item style={{ marginBottom: 0 }}>
            <Button type="primary" htmlType="submit">
              保存设置
            </Button>
          </Form.Item>
        </Form>
      </Card>

      <Card title="工具配置" style={{ marginBottom: 16 }}>
        {toolsLoading ? (
          <div style={{ textAlign: 'center', padding: 24 }}>
            <Spin />
          </div>
        ) : toolConfigs.length === 0 ? (
          <Text type="secondary">暂无可用工具</Text>
        ) : (
          Object.entries(groupByCategory(toolConfigs)).map(([cat, tools]) => (
            <Card
              key={cat}
              title={cat}
              size="small"
              style={{ marginBottom: 12 }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {tools.map((tool) => (
                  <div key={tool.name} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div>
                      <Text>{tool.display_name || tool.name}</Text>
                      {!tool.available && (
                        <Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>（不可用）</Text>
                      )}
                    </div>
                    <Switch
                      checked={tool.enabled}
                      disabled={!tool.available || toggling === tool.name}
                      loading={toggling === tool.name}
                      onChange={(checked) => handleToggleTool(tool.name, checked)}
                    />
                  </div>
                ))}
              </div>
            </Card>
          ))
        )}
      </Card>

      <Card title="MCP 配置" style={{ marginBottom: 16 }}>
        {mcpServers.length > 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {mcpServers.map((srv) => (
              <div key={srv.server_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                <div>
                  <Space>
                    <Text>{srv.name}</Text>
                    <Tag>{srv.transport}</Tag>
                    <Badge status={srv.status === 'connected' ? 'success' : srv.status === 'error' ? 'error' : 'default'} />
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {srv.status === 'connected' ? '已连接' : srv.status === 'error' ? '连接失败' : '未连接'}
                    </Text>
                  </Space>
                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      命名空间: {srv.namespace} | 工具数: {srv.tools_count}
                    </Text>
                  </div>
                </div>
                <Switch
                  checked={srv.enabled}
                  checkedChildren="启用"
                  unCheckedChildren="禁用"
                />
              </div>
            ))}
          </div>
        ) : (
          <Text type="secondary">暂未配置 MCP 服务器，请在管理面板中添加</Text>
        )}
      </Card>

      <Card title="高级设置" style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text>流式响应</Text>
            <Switch
              checked={streamMode}
              onChange={(v) => setStreamMode(v)}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text>请求超时时间（秒）</Text>
            <InputNumber
              min={10}
              max={600}
              value={requestTimeout}
              onChange={(v) => setRequestTimeout(v ?? 120)}
              style={{ width: 120 }}
            />
          </div>
        </div>
      </Card>

      <Card title="关于">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <div><Text type="secondary">版本：</Text><Text>2.0.0</Text></div>
          <div>
            <Text type="secondary">
              企业级 AI 智能体平台，支持多智能体协作、MCP 协议、可插拔基础设施后端。
            </Text>
          </div>
        </div>
      </Card>
    </div>
  )
}
