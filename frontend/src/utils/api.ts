import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
  headers: { 'Content-Type': 'application/json' },
})

// Inject auth token
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Handle 401
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem('access_token')
      window.location.href = '/auth/login'
    }
    return Promise.reject(err)
  },
)

export interface ChatResult {
  session_id: string
  message_id: string
  response: string
  iterations: number
  tool_calls: ToolCall[]
  tokens: Record<string, number>
  errors: Record<string, unknown>[]
  system_prompt?: string
  rounds?: { round: number; llm_text_content: string; llm_raw_response?: object; tool_calls: ToolCall[] }[]
  messages_context?: { index: number; role: string; content: string; tool_calls?: { tool_name: string; arguments: object }[] }[]
  final_prompt_type?: string
}

export interface ToolCall {
  tool: string
  arguments: Record<string, unknown>
  result_summary?: string
  error?: string
  iteration?: number
  duration_ms?: number
}

export interface ChatRequest {
  message: string
  session_id?: string
  stream?: boolean
  model?: string
  temperature?: number
  history?: { role: string; content: string }[]
}

export async function sendMessage(req: ChatRequest): Promise<ChatResult> {
  const { data } = await api.post('/agent/chat', req)
  return data
}

export async function getSessions(): Promise<{ sessions: { session_id: string; created_at: string; status: string; message_count: number; title: string }[] }> {
  const { data } = await api.get('/sessions')
  return data
}

export async function getSession(sessionId: string) {
  const { data } = await api.get(`/sessions/${sessionId}`)
  return data
}

export async function getAdminHealth() {
  const { data } = await api.get('/admin/health')
  return data
}

export async function submitFeedback(messageId: string, ratingType: string, score: number, comment?: string) {
  const { data } = await api.post('/agent/feedback', {
    message_id: messageId,
    rating_type: ratingType,
    score,
    comment,
  })
  return data
}

export async function getFeedbackStats() {
  const { data } = await api.get('/agent/feedback/stats')
  return data
}

export async function deleteSession(sessionId: string) {
  await api.delete(`/sessions/${sessionId}`)
}

export async function updateSessionTitle(sessionId: string, title: string) {
  const { data } = await api.put(`/sessions/${sessionId}`, { title })
  return data
}

export async function getTools() {
  const { data } = await api.get('/tools')
  return data
}

export interface ToolConfigItem {
  name: string
  enabled: boolean
  available: boolean
  display_name: string
  description_zh: string
  category_zh: string
}

export async function getToolConfig(): Promise<{ tools: ToolConfigItem[] }> {
  const { data } = await api.get('/agent/tools/config')
  return data
}

export async function updateToolConfig(tools: Record<string, boolean>): Promise<{ success: boolean; updated: string[] }> {
  const { data } = await api.put('/agent/tools/config', { tools })
  return data
}

export async function getAdminConfig() {
  const { data } = await api.get('/admin/config')
  return data
}

export async function multimodalChat(text: string, images?: string[], sessionId?: string) {
  const { data } = await api.post('/agent/chat/multimodal', {
    text,
    images,
    session_id: sessionId,
  })
  return data
}

// ========== MCP 服务器管理 ==========

export interface MCPServer {
  server_id: string
  name: string
  transport: string
  command: string
  args: string[]
  env: Record<string, string>
  url: string
  namespace: string
  enabled: boolean
  auto_reconnect: boolean
  max_reconnect_attempts: number
  description: string
  status: 'connected' | 'disconnected' | 'connecting' | 'error'
  server_info: Record<string, unknown>
  capabilities: Record<string, unknown>
  tools_count: number
  error: string | null
}

export interface MCPTool {
  tool_name: string
  remote_name: string
  description: string
  enabled: boolean
  input_schema: Record<string, unknown>
  registered: boolean
}

export async function getMCPServers(): Promise<{ servers: MCPServer[] }> {
  const { data } = await api.get('/mcp/servers')
  return data
}

export async function addMCPServer(config: {
  name: string
  transport?: string
  command?: string
  args?: string[]
  env?: Record<string, string>
  url?: string
  namespace?: string
  enabled?: boolean
  description?: string
}) {
  const { data } = await api.post('/mcp/servers', config)
  return data
}

export async function updateMCPServer(serverId: string, updates: Record<string, unknown>) {
  const { data } = await api.put(`/mcp/servers/${serverId}`, updates)
  return data
}

export async function deleteMCPServer(serverId: string) {
  const { data } = await api.delete(`/mcp/servers/${serverId}`)
  return data
}

export async function connectMCPServer(serverId: string) {
  const { data } = await api.post(`/mcp/servers/${serverId}/connect`)
  return data
}

export async function disconnectMCPServer(serverId: string) {
  const { data } = await api.post(`/mcp/servers/${serverId}/disconnect`)
  return data
}

export async function getMCPServerTools(serverId: string): Promise<{ server_id: string; tools: MCPTool[] }> {
  const { data } = await api.get(`/mcp/servers/${serverId}/tools`)
  return data
}

export async function toggleMCPTool(serverId: string, toolName: string, enabled: boolean) {
  const { data } = await api.put(`/mcp/servers/${serverId}/tools/${toolName}/toggle`, { enabled })
  return data
}

// ========== 安全护栏 ==========

export interface SafetyGuard {
  name: string
  action: string
}

export interface SafetyStatus {
  enabled: boolean
  input_guards: SafetyGuard[]
  output_guards: SafetyGuard[]
}

export async function getSafetyStatus(): Promise<SafetyStatus> {
  const { data } = await api.get('/safety/status')
  return data
}

export async function checkSafetyInput(text: string) {
  const { data } = await api.post('/safety/check-input', { text })
  return data
}

export async function checkSafetyOutput(text: string) {
  const { data } = await api.post('/safety/check-output', { text })
  return data
}

// ========== 可观测性 ==========

export interface CostStats {
  total_cost_usd: number
  total_input_tokens: number
  total_output_tokens: number
  sessions: Record<string, unknown>
}

export async function getCostStats(): Promise<CostStats> {
  const { data } = await api.get('/observability/costs')
  return data
}

export async function getAuditLogs(limit: number = 50, offset: number = 0) {
  const { data } = await api.get('/observability/audit', { params: { limit, offset } })
  return data
}

// ========== 长期记忆 ==========

export async function getMemoryEntries(userId: string, query: string, topK: number = 10) {
  const { data } = await api.get('/memory/long-term', { params: { user_id: userId, query, top_k: topK } })
  return data
}

export async function deleteMemoryEntry(memoryId: string) {
  const { data } = await api.delete(`/memory/long-term/${memoryId}`)
  return data
}

// ========== 偏好数据导出 ==========

export async function exportPreferences(format: string = 'all', outputDir: string = 'data/', minScoreDelta: number = 1.0, limit: number = 1000) {
  const { data } = await api.post('/admin/preferences/export', {
    format,
    output_dir: outputDir,
    min_score_delta: minScoreDelta,
    limit,
  })
  return data
}

// ========== 多 Agent 协作 ==========

export async function getMultiAgentInfo() {
  const { data } = await api.get('/multi-agent/agents')
  return data
}

export async function executeMultiAgentGoal(goal: string, sessionId?: string) {
  const { data } = await api.post('/multi-agent/execute', { goal, session_id: sessionId })
  return data
}

export default api
