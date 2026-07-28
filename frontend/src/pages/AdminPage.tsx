import { useState, useEffect } from 'react'
import { Card, Statistic, Row, Col, Table, Tag, Typography, Spin, Button, Switch, message, Modal, Form, Input, Select, Badge, Space, Popconfirm, Divider } from 'antd'
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  ThunderboltOutlined,
  ToolOutlined,
  ReloadOutlined,
  PlusOutlined,
  LinkOutlined,
  DisconnectOutlined,
  DeleteOutlined,
  ApiOutlined,
  ExportOutlined,
  EditOutlined,
} from '@ant-design/icons'
import { getAdminHealth, getFeedbackStats, getToolConfig, updateToolConfig, getAdminConfig, getMCPServers, addMCPServer, updateMCPServer, deleteMCPServer, connectMCPServer, disconnectMCPServer, getMCPServerTools, toggleMCPTool, exportPreferences } from '../utils/api'
import type { ToolConfigItem, MCPServer, MCPTool } from '../utils/api'

const { Text, Title } = Typography

const statusColorMap: Record<string, string> = {
  connected: 'green',
  disconnected: 'default',
  connecting: 'processing',
  error: 'red',
}

const statusTextMap: Record<string, string> = {
  connected: '已连接',
  disconnected: '未连接',
  connecting: '连接中',
  error: '连接失败',
}

export default function AdminPage() {
  const [health, setHealth] = useState<any>(null)
  const [config, setConfig] = useState<any>(null)
  const [fbStats, setFbStats] = useState<any>(null)
  const [toolConfigs, setToolConfigs] = useState<ToolConfigItem[]>([])
  const [mcpServers, setMcpServers] = useState<MCPServer[]>([])
  const [mcpTools, setMcpTools] = useState<Record<string, MCPTool[]>>({})
  const [loading, setLoading] = useState(true)
  const [toggling, setToggling] = useState<string | null>(null)
  const [mcpModalOpen, setMcpModalOpen] = useState(false)
  const [mcpEditingId, setMcpEditingId] = useState<string | null>(null)
  const [mcpConnecting, setMcpConnecting] = useState<string | null>(null)
  const [mcpForm] = Form.useForm()

  const fetchData = () => {
    setLoading(true)
    Promise.all([
      getAdminHealth().catch(() => null),
      getFeedbackStats().catch(() => null),
      getToolConfig().catch(() => null),
      getAdminConfig().catch(() => null),
      getMCPServers().catch(() => ({ servers: [] })),
    ]).then(([h, f, tc, c, mcp]) => {
      setHealth(h)
      setFbStats(f)
      setToolConfigs(tc?.tools ?? [])
      setConfig(c)
      setMcpServers(mcp?.servers ?? [])
      setLoading(false)
    }).catch(() => {
      setLoading(false)
    })
  }

  useEffect(() => {
    fetchData()
  }, [])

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

  const handleAddMCPServer = async (values: any) => {
    try {
      const transport = values.transport || 'stdio'
      const config: any = {
        name: values.name,
        transport,
        command: values.command || '',
        args: values.args ? values.args.split('\n').map((s: string) => s.trim()).filter(Boolean) : [],
        namespace: values.namespace || '',
        enabled: true,
        description: values.description || '',
      }
      // 根据传输方式添加对应字段
      if (transport === 'http_sse' || transport === 'websocket') {
        config.url = values.url || ''
      } else {
        config.env = values.env ? Object.fromEntries(
          values.env.split('\n').filter(Boolean).map((line: string) => {
            const idx = line.indexOf('=')
            return [line.slice(0, idx), line.slice(idx + 1)]
          })
        ) : {}
      }
      await addMCPServer(config)
      message.success('MCP 服务器添加成功')
      setMcpModalOpen(false)
      mcpForm.resetFields()
      const mcpData = await getMCPServers().catch(() => ({ servers: [] }))
      setMcpServers(mcpData?.servers ?? [])
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '添加失败')
    }
  }

  const handleEditMCPServer = (record: MCPServer) => {
    setMcpEditingId(record.server_id)
    mcpForm.setFieldsValue({
      name: record.name,
      transport: record.transport,
      command: record.command,
      args: record.args?.join('\n') || '',
      url: record.url || '',
      env: record.env ? Object.entries(record.env).map(([k, v]) => `${k}=${v}`).join('\n') : '',
      namespace: record.namespace,
      description: record.description,
    })
    setMcpModalOpen(true)
  }

  const handleUpdateMCPServer = async (values: any) => {
    if (!mcpEditingId) return
    try {
      const transport = values.transport || 'stdio'
      const updates: any = {
        name: values.name,
        transport,
        command: values.command || '',
        args: values.args ? values.args.split('\n').map((s: string) => s.trim()).filter(Boolean) : [],
        namespace: values.namespace || '',
        description: values.description || '',
      }
      if (transport === 'http_sse' || transport === 'websocket') {
        updates.url = values.url || ''
      } else {
        updates.env = values.env ? Object.fromEntries(
          values.env.split('\n').filter(Boolean).map((line: string) => {
            const idx = line.indexOf('=')
            return [line.slice(0, idx), line.slice(idx + 1)]
          })
        ) : {}
      }
      await updateMCPServer(mcpEditingId, updates)
      message.success('MCP 服务器更新成功')
      setMcpModalOpen(false)
      setMcpEditingId(null)
      mcpForm.resetFields()
      const mcpData = await getMCPServers().catch(() => ({ servers: [] }))
      setMcpServers(mcpData?.servers ?? [])
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '更新失败')
    }
  }

  const handleConnectMCP = async (serverId: string) => {
    setMcpConnecting(serverId)
    try {
      await connectMCPServer(serverId)
      message.success('连接成功')
      const mcpData = await getMCPServers().catch(() => ({ servers: [] }))
      setMcpServers(mcpData?.servers ?? [])
      const toolsData = await getMCPServerTools(serverId).catch(() => ({ tools: [] }))
      setMcpTools((prev) => ({ ...prev, [serverId]: toolsData?.tools ?? [] }))
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '连接失败')
    } finally {
      setMcpConnecting(null)
    }
  }

  const handleDisconnectMCP = async (serverId: string) => {
    setMcpConnecting(serverId)
    try {
      await disconnectMCPServer(serverId)
      message.success('已断开')
      const mcpData = await getMCPServers().catch(() => ({ servers: [] }))
      setMcpServers(mcpData?.servers ?? [])
      setMcpTools((prev) => {
        const next = { ...prev }
        delete next[serverId]
        return next
      })
    } catch {
      message.error('断开失败')
    } finally {
      setMcpConnecting(null)
    }
  }

  const handleDeleteMCP = async (serverId: string) => {
    try {
      await deleteMCPServer(serverId)
      message.success('已删除')
      const mcpData = await getMCPServers().catch(() => ({ servers: [] }))
      setMcpServers(mcpData?.servers ?? [])
    } catch {
      message.error('删除失败')
    }
  }

  const handleToggleMCPTool = async (serverId: string, toolName: string, enabled: boolean) => {
    try {
      await toggleMCPTool(serverId, toolName, enabled)
      setMcpTools((prev) => ({
        ...prev,
        [serverId]: (prev[serverId] || []).map((t) =>
          t.tool_name === toolName ? { ...t, enabled } : t
        ),
      }))
      message.success(`${toolName} 已${enabled ? '启用' : '禁用'}`)
    } catch {
      message.error('操作失败')
    }
  }

  const handleExpandMCPTools = async (serverId: string) => {
    if (mcpTools[serverId]) {
      setMcpTools((prev) => {
        const next = { ...prev }
        delete next[serverId]
        return next
      })
      return
    }
    try {
      const toolsData = await getMCPServerTools(serverId)
      setMcpTools((prev) => ({ ...prev, [serverId]: toolsData?.tools ?? [] }))
    } catch {
      message.error('获取工具列表失败')
    }
  }

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: 80 }}>
        <Spin size="large" />
      </div>
    )
  }

  const healthData = health || {}
  const feedbackData = fbStats || {}
  const configData = config || {}
  const isHealthy = healthData.status === 'ok'
  const enabledCount = toolConfigs.filter((t) => t.enabled).length

  return (
    <div style={{ padding: 24, maxWidth: 1000, margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <Title level={4} style={{ marginBottom: 0 }}>管理面板</Title>
        <Button icon={<ReloadOutlined />} onClick={fetchData}>
          刷新
        </Button>
      </div>

      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="后端状态"
              value={isHealthy ? '正常' : '异常'}
              valueStyle={{ color: isHealthy ? '#22c55e' : '#ef4444' }}
              prefix={isHealthy ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="LLM 服务商"
              value={healthData.provider || 'N/A'}
              prefix={<ThunderboltOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="已启用工具"
              value={enabledCount}
              suffix={`/ ${toolConfigs.length}`}
              prefix={<ToolOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} md={6}>
          <Card>
            <Statistic
              title="MCP 服务器"
              value={mcpServers.filter((s) => s.status === 'connected').length}
              suffix={`/ ${mcpServers.length}`}
              prefix={<ApiOutlined />}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} md={12}>
          <Card title="反馈统计" extra={
            <Button size="small" icon={<ExportOutlined />} onClick={async () => {
              try {
                const result = await exportPreferences('all')
                message.success(`导出成功: ${JSON.stringify(result)}`)
              } catch { message.error('导出失败') }
            }}>导出偏好数据</Button>
          }>
            {feedbackData.breakdown ? (
              <Table
                dataSource={Object.entries(feedbackData.breakdown).map(([key, val]: [string, any]) => ({
                  key,
                  rating: key,
                  score: val,
                }))}
                columns={[
                  { title: '评分', dataIndex: 'rating', key: 'rating', render: (v: string) => <Tag>{v}</Tag> },
                  { title: '数量', dataIndex: 'score', key: 'score' },
                ]}
                pagination={false}
                size="small"
              />
            ) : (
              <Text type="secondary">暂无反馈数据</Text>
            )}
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card title="系统信息">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div>
                <Text type="secondary">模型：</Text>
                <Text>{healthData.model || 'N/A'}</Text>
              </div>
              <div>
                <Text type="secondary">LLM 模型版本：</Text>
                <Text>{configData.llm?.model || healthData.model || 'N/A'}</Text>
              </div>
              <div>
                <Text type="secondary">Agent 最大迭代次数：</Text>
                <Text>{configData.agent?.max_iterations ?? 'N/A'}</Text>
              </div>
              <div>
                <Text type="secondary">向量存储：</Text>
                <Text>{configData.memory?.long_term?.store || '内存'}</Text>
              </div>
              <div>
                <Text type="secondary">会话存储：</Text>
                <Text>{configData.memory?.short_term?.store || '内存'}</Text>
              </div>
              <div>
                <Text type="secondary">审计存储：</Text>
                <Text>{configData.observability?.audit?.store || '文件'}</Text>
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col span={24}>
          <Card
            title="MCP 服务器"
            extra={
              <Button
                type="primary"
                size="small"
                icon={<PlusOutlined />}
                onClick={() => setMcpModalOpen(true)}
              >
                添加服务器
              </Button>
            }
          >
            {mcpServers.length > 0 ? (
              <Table
                dataSource={mcpServers.map((s) => ({ ...s, key: s.server_id }))}
                columns={[
                  {
                    title: '名称',
                    dataIndex: 'name',
                    key: 'name',
                    render: (name: string, record: MCPServer) => (
                      <div>
                        <div>{name}</div>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          命名空间: {record.namespace || '-'}
                        </Text>
                      </div>
                    ),
                  },
                  {
                    title: '传输方式',
                    dataIndex: 'transport',
                    key: 'transport',
                    render: (t: string) => <Tag>{t}</Tag>,
                  },
                  {
                    title: '状态',
                    dataIndex: 'status',
                    key: 'status',
                    render: (status: string, record: MCPServer) => (
                      <Space>
                        <Badge status={statusColorMap[status] as any} />
                        <span>{statusTextMap[status] || status}</span>
                        {record.error && (
                          <Text type="danger" style={{ fontSize: 12 }}>({record.error})</Text>
                        )}
                      </Space>
                    ),
                  },
                  {
                    title: '工具数',
                    dataIndex: 'tools_count',
                    key: 'tools_count',
                    render: (count: number, record: MCPServer) => (
                      <Button
                        type="link"
                        size="small"
                        onClick={() => handleExpandMCPTools(record.server_id)}
                      >
                        {count}
                      </Button>
                    ),
                  },
                  {
                    title: '操作',
                    key: 'action',
                    render: (_: any, record: MCPServer) => (
                      <Space>
                        {record.status === 'connected' ? (
                          <Button
                            size="small"
                            icon={<DisconnectOutlined />}
                            loading={mcpConnecting === record.server_id}
                            onClick={() => handleDisconnectMCP(record.server_id)}
                          >
                            断开
                          </Button>
                        ) : (
                          <Button
                            size="small"
                            type="primary"
                            icon={<LinkOutlined />}
                            loading={mcpConnecting === record.server_id}
                            onClick={() => handleConnectMCP(record.server_id)}
                          >
                            连接
                          </Button>
                        )}
                        <Button
                          size="small"
                          icon={<EditOutlined />}
                          onClick={() => handleEditMCPServer(record)}
                        />
                        <Popconfirm
                          title="确定删除此 MCP 服务器？"
                          onConfirm={() => handleDeleteMCP(record.server_id)}
                        >
                          <Button size="small" danger icon={<DeleteOutlined />} />
                        </Popconfirm>
                      </Space>
                    ),
                  },
                ]}
                pagination={false}
                size="small"
                expandable={{
                  expandedRowKeys: Object.keys(mcpTools),
                  expandedRowRender: (record: MCPServer) => {
                    const tools = mcpTools[record.server_id] || []
                    if (tools.length === 0) {
                      return <Text type="secondary">暂无远程工具</Text>
                    }
                    return (
                      <Table
                        dataSource={tools.map((t) => ({ ...t, key: t.tool_name }))}
                        columns={[
                          { title: '工具名', dataIndex: 'tool_name', key: 'tool_name' },
                          { title: '远程名', dataIndex: 'remote_name', key: 'remote_name' },
                          { title: '描述', dataIndex: 'description', key: 'description', ellipsis: true },
                          {
                            title: '状态',
                            key: 'status',
                            render: (_: any, t: MCPTool) => (
                              t.enabled
                                ? <Tag color="green">已启用</Tag>
                                : <Tag color="red">已禁用</Tag>
                            ),
                          },
                          {
                            title: '操作',
                            key: 'action',
                            render: (_: any, t: MCPTool) => (
                              <Switch
                                size="small"
                                checked={t.enabled}
                                onChange={(checked) => handleToggleMCPTool(record.server_id, t.tool_name, checked)}
                              />
                            ),
                          },
                        ]}
                        pagination={false}
                        size="small"
                      />
                    )
                  },
                }}
              />
            ) : (
              <Text type="secondary">暂未配置 MCP 服务器</Text>
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col span={24}>
          <Card title="工具列表">
            {toolConfigs.length > 0 ? (
              <Table
                dataSource={toolConfigs.map((t) => ({ ...t, key: t.name }))}
                columns={[
                  {
                    title: '工具名称',
                    dataIndex: 'name',
                    key: 'name',
                    render: (_: string, record: ToolConfigItem) => (
                      <div>
                        <div>{record.display_name || record.name}</div>
                        <Text type="secondary" style={{ fontSize: 12 }}>{record.name}</Text>
                      </div>
                    ),
                  },
                  {
                    title: '分类',
                    dataIndex: 'category_zh',
                    key: 'category_zh',
                  },
                  {
                    title: '描述',
                    dataIndex: 'description_zh',
                    key: 'description_zh',
                    ellipsis: true,
                  },
                  {
                    title: '状态',
                    key: 'status',
                    render: (_: any, record: ToolConfigItem) => {
                      if (!record.available) {
                        return <Tag color="default">不可用</Tag>
                      }
                      return record.enabled
                        ? <Tag color="green">已启用</Tag>
                        : <Tag color="red">已禁用</Tag>
                    },
                  },
                  {
                    title: '操作',
                    key: 'action',
                    render: (_: any, record: ToolConfigItem) => (
                      <Switch
                        size="small"
                        checked={record.enabled}
                        disabled={!record.available || toggling === record.name}
                        loading={toggling === record.name}
                        onChange={(checked) => handleToggleTool(record.name, checked)}
                      />
                    ),
                  },
                ]}
                pagination={false}
                size="small"
              />
            ) : (
              <Text type="secondary">暂无数据</Text>
            )}
          </Card>
        </Col>
      </Row>

      <Modal
        title={mcpEditingId ? '编辑 MCP 服务器' : '添加 MCP 服务器'}
        open={mcpModalOpen}
        onCancel={() => { setMcpModalOpen(false); setMcpEditingId(null); mcpForm.resetFields() }}
        onOk={() => mcpForm.submit()}
      >
        <Form form={mcpForm} layout="vertical" onFinish={mcpEditingId ? handleUpdateMCPServer : handleAddMCPServer}>
          <Form.Item name="name" label="服务器名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="如: RAG 知识库" />
          </Form.Item>
          <Form.Item name="transport" label="传输方式" initialValue="stdio">
            <Select options={[
              { label: 'Stdio (子进程)', value: 'stdio' },
              { label: 'HTTP+SSE (远程)', value: 'http_sse' },
              { label: 'WebSocket (远程)', value: 'websocket' },
            ]} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.transport !== cur.transport}>
            {({ getFieldValue }) => {
              const transport = getFieldValue('transport') || 'stdio'
              return transport === 'stdio' ? (
                <>
                  <Form.Item name="command" label="可执行文件路径" rules={[{ required: true, message: '请输入命令' }]}>
                    <Input placeholder="如: python 或 d:/path/to/python.exe" />
                  </Form.Item>
                  <Form.Item name="args" label="命令行参数（每行一个）">
                    <Input.TextArea rows={2} placeholder="如:&#10;d:/path/to/mcp_server.py&#10;--verbose" />
                  </Form.Item>
                  <Form.Item name="env" label="环境变量（每行一个 KEY=VALUE）">
                    <Input.TextArea rows={2} placeholder="如: REST_API_BASE_URL=http://localhost:8001" />
                  </Form.Item>
                </>
              ) : (
                <Form.Item name="url" label="服务器 URL" rules={[{ required: true, message: '请输入 URL' }]}>
                  <Input placeholder={transport === 'http_sse' ? '如: http://localhost:9000' : '如: ws://localhost:9001/ws'} />
                </Form.Item>
              )
            }}
          </Form.Item>
          <Form.Item name="namespace" label="命名空间前缀" rules={[{ required: true, message: '请输入命名空间' }]}>
            <Input placeholder="如: rag (注册后工具名为 rag_xxx)" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} placeholder="服务器功能描述" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
