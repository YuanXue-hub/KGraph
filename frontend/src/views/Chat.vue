<template>
  <div class="chat-page">
    <!-- 左侧会话列表（极简深灰风格） -->
    <aside class="chat-sidebar">
      <div class="sidebar-header">
        <el-button class="new-chat-btn" @click="newChat">
          <el-icon class="btn-icon"><Plus /></el-icon>
          <span>新建对话</span>
        </el-button>
      </div>

      <div class="sidebar-list">
        <div
          v-for="(s, i) in sessions"
          :key="s.sessionId"
          class="session-item"
          :class="{ current: i === currentSessionIndex }"
          @click="switchSession(i)"
        >
          <div class="session-dot"></div>
          <span class="session-title">{{ s.title }}</span>
          <span class="session-delete" @click.stop="deleteSession(i)" title="删除会话">
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6h14zM10 11v6M14 11v6" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </span>
        </div>
        <div v-if="sessions.length === 0" class="empty-sessions">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M8 10h8M8 14h5M6 3h9l5 5v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <span>暂无历史对话</span>
        </div>
      </div>

      <div class="sidebar-footer">
        <div class="footer-brand">
          <div class="brand-dot"></div>
          <span>KGraph · 图谱问答</span>
        </div>
      </div>
    </aside>

    <!-- 右侧主对话区（纯白极简） -->
    <main class="chat-main">
      <!-- 顶部模型选择栏（极简无边框） -->
      <header class="chat-header">
        <div class="header-inner">
          <div class="model-select-wrapper">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" class="model-icon">
              <circle cx="12" cy="6" r="3"/>
              <circle cx="6" cy="18" r="3"/>
              <circle cx="18" cy="18" r="3"/>
              <path d="M12 9v3m0 3 4.5 4.5M12 12l-4.5 4.5" stroke-linecap="round"/>
            </svg>
            <el-select
              v-model="selectedModelId"
              placeholder="请选择图谱模型"
              filterable
              class="model-select"
              @change="onModelChange"
            >
              <el-option
                v-for="m in modelOptions"
                :key="m.value"
                :label="m.label"
                :value="m.value"
              />
            </el-select>
          </div>
          <span v-if="!selectedModelId" class="header-hint">选择模型后即可开始提问</span>
        </div>
      </header>

      <!-- 消息流区域 -->
      <div class="chat-messages" ref="messagesRef">
        <!-- 空态：欢迎页 -->
        <div v-if="messages.length === 0" class="chat-empty">
          <div class="empty-logo">
            <KgLogo :size="56" />
          </div>
          <h1 class="empty-title">你好，我是 KGraph 助手</h1>
          <p class="empty-subtitle">我可以基于选定的知识图谱，帮你查询实体、关系及统计信息。</p>

          <div class="quick-grid">
            <div
              v-for="(q, i) in quickQuestions"
              :key="i"
              class="quick-card"
              @click="sendMessage(q)"
            >
              <div class="quick-icon">
                <svg v-if="i===0" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7">
                  <path d="M4 6h16M4 12h10M4 18h16" stroke-linecap="round"/>
                </svg>
                <svg v-else-if="i===1" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7">
                  <path d="M3 3v18h18" stroke-linecap="round"/>
                  <path d="M7 15l4-5 3 3 5-7" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
                <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7">
                  <circle cx="11" cy="11" r="7"/>
                  <path d="m20 20-3.5-3.5" stroke-linecap="round"/>
                </svg>
              </div>
              <div class="quick-text">
                <div class="quick-title">{{ q.split('？')[0] }}？</div>
                <div class="quick-desc">{{ quickDescs[i] }}</div>
              </div>
              <div class="quick-arrow">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M9 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
              </div>
            </div>
          </div>
        </div>

        <!-- 消息列表 -->
        <div v-else class="messages-flow">
          <div
            v-for="(msg, idx) in messages"
            :key="msg.id"
            class="msg-row"
            :class="msg.role"
          >
            <!-- 用户消息（浅色底，无头像） -->
            <template v-if="msg.role === 'user'">
              <div class="user-bubble">
                <div class="user-text">{{ msg.content }}</div>
              </div>
            </template>

            <!-- AI 消息（无气泡，无头像，纯文字布局） -->
            <template v-else>
              <div class="ai-body">
                <!-- 思考过程卡片（DeepSeek风格） -->
                <div
                  v-if="msg.displayThinking || msg.thinkingBuffer || msg.thinking"
                  class="think-card"
                  :class="{ collapsed: msg.thinkCollapsed, active: !msg.thinkCollapsed }"
                >
                  <button
                    type="button"
                    class="think-trigger"
                    @click.stop="msg.thinkCollapsed = !msg.thinkCollapsed"
                  >
                    <span class="think-indicator">
                      <span class="think-dot" :class="{ pulse: msg.streaming }"></span>
                    </span>
                    <span class="think-label">
                      已深度思考
                      <b v-if="!msg.streaming && msg.thinkSeconds > 0">{{ msg.thinkSeconds }} 秒</b>
                      <b v-else>中…</b>
                    </span>
                    <svg
                      viewBox="0 0 24 24"
                      width="14"
                      height="14"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      class="think-chevron"
                      :class="{ flip: !msg.thinkCollapsed }"
                    >
                      <path d="M6 9l6 6 6-6" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                  </button>
                  <div class="think-panel" v-show="!msg.thinkCollapsed">
                    <div class="think-content">{{ msg.displayThinking || '' }}</div>
                    <!-- 打字机流还在继续时显示的光标 -->
                    <span v-if="msg.streaming && !msg.thinkDone" class="caret think-caret"></span>
                  </div>
                </div>

                <!-- 工具调用列表（紧凑卡片） -->
                <div class="toolcall-list">
                  <div
                    v-for="(tc, ti) in msg.toolCalls"
                    :key="'tc-' + ti"
                    class="tc-item"
                    :class="[tc.status, { open: !tc.collapsed }]"
                  >
                    <button type="button" class="tc-head" @click.stop="tc.collapsed = !tc.collapsed">
                      <span class="tc-status-icon">
                        <svg v-if="tc.status === 'running'" viewBox="0 0 24 24" width="12" height="12" class="spin">
                          <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2.4" stroke-dasharray="40 60" stroke-linecap="round"/>
                        </svg>
                        <svg v-else viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.6">
                          <path d="M5 12l4 4 10-10" stroke-linecap="round" stroke-linejoin="round"/>
                        </svg>
                      </span>
                      <span class="tc-name">调用 {{ tc.tool || '工具' }}</span>
                      <span v-if="tc.status === 'done' && tc.durationMs > 0" class="tc-meta">{{ (tc.durationMs / 1000).toFixed(1) }}s</span>
                      <svg
                        viewBox="0 0 24 24" width="14" height="14" fill="none"
                        stroke="currentColor" stroke-width="2"
                        class="tc-chevron" :class="{ open: !tc.collapsed }"
                      >
                        <path d="M6 9l6 6 6-6" stroke-linecap="round" stroke-linejoin="round"/>
                      </svg>
                    </button>
                    <div class="tc-panel" v-show="!tc.collapsed">
                      <div class="tc-section">
                        <div class="tc-section-title">参数</div>
                        <pre class="tc-pre">{{ formatJson(tc.input) }}</pre>
                      </div>
                      <div class="tc-section" v-if="tc.output">
                        <div class="tc-section-title">结果</div>
                        <pre class="tc-pre">{{ formatJson(tc.output) }}</pre>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- 正式回答（Markdown渲染） -->
                <div
                  class="answer-content"
                  v-if="msg.displayContent || msg.contentBuffer || msg.content"
                >
                  <div v-html="renderMarkdown(msg.displayContent || '')"></div>
                  <!-- 流式过程中的闪烁光标 -->
                  <span v-if="msg.streaming && !msg.answerDone" class="caret"></span>
                </div>

                <!-- 初始加载小圆点 -->
                <div v-if="msg.streaming && isTotallyEmpty(msg)" class="first-dots">
                  <span></span><span></span><span></span>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>

      <!-- 底部输入区（DeepSeek风格） -->
      <footer class="chat-footer">
        <!-- 推导关系确认卡片：浮在输入框上方，等待用户逐条决策 -->
        <div v-if="pendingConfirmMsg" class="confirm-panel" :class="{ collapsed: confirmCollapsed }">
          <template v-if="!confirmCollapsed">
            <div class="cp-head">
              <span class="cp-eyebrow">人工审核</span>
              <button type="button" class="cp-close" title="收起" @click.stop="confirmCollapsed = true">✕</button>
            </div>
            <div class="cp-title">这 {{ pendingConfirmMsg.derivations.length }} 条推导关系是否接受？</div>
            <p class="cp-subtitle">接受的会写入图谱，拒绝的不会写入，之后可以继续追问。</p>

            <div class="cp-list">
              <div
                v-for="item in pagedConfirmItems"
                :key="'cp-' + item.index"
                class="cp-item"
                :class="{
                  'is-confirm': pendingConfirmMsg.derivationDecisions[item.index] === true,
                  'is-reject': pendingConfirmMsg.derivationDecisions[item.index] === false
                }"
              >
                <span class="cp-index">{{ item.index + 1 }}</span>
                <div class="cp-body">
                  <div class="cp-triple">
                    <span class="cp-node">{{ item.d.head }}</span>
                    <span class="cp-pred">{{ item.d.predicate }}</span>
                    <span class="cp-arrow">→</span>
                    <span class="cp-node">{{ item.d.tail }}</span>
                  </div>
                  <div class="cp-hint">
                    <span>{{ ruleSourceLabel(item.d) }}</span>
                    <span v-if="item.d.confidence != null" class="cp-dot">·</span>
                    <span v-if="item.d.confidence != null">置信度 {{ confidenceLabel(item.d) }}</span>
                    <template v-if="item.d.facts && item.d.facts.length">
                      <span class="cp-dot">·</span>
                      <span class="cp-facts">{{ item.d.facts.join('；') }}</span>
                    </template>
                  </div>
                </div>
                <div class="cp-decide">
                  <button
                    type="button"
                    class="cp-pill cp-pill-yes"
                    :class="{ active: pendingConfirmMsg.derivationDecisions[item.index] === true }"
                    @click.stop="setDerivationDecision(pendingConfirmMsg, item.index, true)"
                  >接受</button>
                  <button
                    type="button"
                    class="cp-pill cp-pill-no"
                    :class="{ active: pendingConfirmMsg.derivationDecisions[item.index] === false }"
                    @click.stop="setDerivationDecision(pendingConfirmMsg, item.index, false)"
                  >拒绝</button>
                </div>
              </div>
            </div>

            <div v-if="confirmTotalPages > 1" class="cp-pager">
              <button
                type="button"
                class="cp-page-btn"
                :disabled="confirmPage <= 1"
                @click.stop="confirmPage--"
              >上一页</button>
              <span class="cp-page-info">{{ confirmPage }} / {{ confirmTotalPages }}</span>
              <button
                type="button"
                class="cp-page-btn"
                :disabled="confirmPage >= confirmTotalPages"
                @click.stop="confirmPage++"
              >下一页</button>
            </div>

            <div class="cp-foot">
              <span class="cp-meta">
                已接受 {{ decisionCount(pendingConfirmMsg, true) }}
                <span class="cp-meta-dim">/ 共 {{ pendingConfirmMsg.derivations.length }}</span>
              </span>
              <div class="cp-actions">
                <button type="button" class="cp-btn cp-btn-ghost" @click.stop="decideAll(pendingConfirmMsg, false)">全部拒绝</button>
                <button
                  type="button"
                  class="cp-btn cp-btn-primary"
                  :disabled="!allDerivationsDecided(pendingConfirmMsg)"
                  @click.stop="submitDerivations(pendingConfirmMsg)"
                >确认</button>
              </div>
            </div>
          </template>

          <button v-else type="button" class="cp-collapsed-bar" @click.stop="confirmCollapsed = false">
            <span class="cp-collapsed-dot"></span>
            {{ pendingConfirmMsg.derivations.length }} 条推导关系待审核
            <span class="cp-collapsed-action">展开</span>
          </button>
        </div>

        <div class="footer-inner">
          <div class="input-shell" :class="{ focused: inputFocused, sending: sending }">
            <el-input
              v-model="inputText"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 6 }"
              placeholder="给 KGraph 发送消息… （Enter 发送 / Shift+Enter 换行）"
              :disabled="sending"
              @keydown.enter.exact.prevent="sendMessage()"
              @focus="inputFocused = true"
              @blur="inputFocused = false"
              class="chat-input"
            />
            <div class="input-toolbar">
              <div class="tools-left">
                <span class="toolbar-spacer"></span>
              </div>
              <div class="tools-right">
                <!-- LLM 模型选择（Trae Work 风格：纯文本 + 下拉箭头，无框无底色） -->
                <el-dropdown
                  trigger="click"
                  placement="top-end"
                  @command="onLlmModelChange"
                  popper-class="llm-model-dropdown"
                  :disabled="llmLoading || sending || !llmModels.length"
                >
                  <span class="llm-model-trigger" :title="llmCurrentName">
                    {{ llmCurrentName }}
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" class="llm-trigger-caret">
                      <path d="M6 9l6 6 6-6" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                  </span>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        v-for="m in llmModels"
                        :key="m.id"
                        :command="m.id"
                        class="llm-dd-item"
                      >
                        <span class="llm-dd-name">{{ m.displayName }}</span>
                        <span v-if="m.id === selectedLlmModelId" class="llm-dd-check">✓</span>
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
                <button
                  class="send-btn"
                  :disabled="!canSend || sending"
                  @click="sendMessage()"
                  :title="sending ? '正在发送…' : '发送'"
                >
                  <svg v-if="!sending" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M12 19V5M5 12l7-7 7 7" stroke-linecap="round" stroke-linejoin="round"/>
                  </svg>
                  <svg v-else viewBox="0 0 24 24" width="18" height="18" class="spin-slow">
                    <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2.4" stroke-dasharray="40 60" stroke-linecap="round"/>
                  </svg>
                </button>
              </div>
            </div>
          </div>
          <div class="footer-bottom">
            <p class="disclaimer">内容由 AI 结合图谱数据生成，重要信息建议自行核实</p>
          </div>
        </div>
      </footer>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { projectApi, modelApi } from '@/api'
import { marked } from 'marked'
import KgLogo from '@/components/KgLogo.vue'

// ========== 类型定义 ==========
interface ToolCall {
  tool: string
  input: string
  output: string
  status: 'running' | 'done'
  collapsed: boolean
  startedAt: number
  durationMs: number
}

interface DerivationCandidate {
  head: string
  predicate: string
  tail: string
  confidence: number
  rule_id: string
  rule_name: string
  facts: string[]
}

interface Message {
  id: string
  role: 'user' | 'ai'
  /** 完整最终内容（SSE收全后） */
  content: string
  /** 完整思考内容 */
  thinking: string
  toolCalls: ToolCall[]
  thinkCollapsed: boolean
  streaming: boolean

  /** 待消费的缓冲内容（打字机队列） */
  contentBuffer: string
  thinkingBuffer: string
  /** 当前已显示内容（打字机推进） */
  displayContent: string
  displayThinking: string

  thinkDone: boolean
  answerDone: boolean
  thinkSeconds: number
  thinkStartAt: number

  /** 推导关系确认候选（interrupt 事件下发） */
  derivations: DerivationCandidate[]
  awaitingConfirm: boolean
  /** 每个候选的决策：true=确认写边，false=拒绝，null=未决定 */
  derivationDecisions: (boolean | null)[]
}

// ========== 快速问题 ==========
const quickQuestions = [
  '当前图谱中有哪些实体类型',
  '帮我统计图谱的节点和关系数量',
  '搜索普京相关的实体和关系',
]
const quickDescs = [
  '查看图谱本体 Schema 概览',
  '用数据概览了解图谱规模',
  '深度探索特定实体的关系网络',
]

// ========== 响应式数据 ==========
interface ChatSession {
  sessionId: string
  title: string
  messages: Message[]
  createdAt: number
}

const sessions = ref<ChatSession[]>([])
const currentSessionIndex = ref(0)
const messages = ref<Message[]>([])
const inputText = ref('')
const sending = ref(false)
const inputFocused = ref(false)
const selectedModelId = ref<number>()
const modelOptions = ref<{ label: string; value: number }[]>([])

// LLM 模型选择（右下角，Trae Work 风格）：llm_model 表，记住上次选择，默认 deepseek-chat
interface LlmModel { id: number; provider: string; modelName: string; displayName: string; isReasoner: boolean }
const llmModels = ref<LlmModel[]>([])
const llmLoading = ref(true)
const selectedLlmModelId = ref<number>()

const llmCurrentName = computed(() => {
  if (llmLoading.value) return '加载中…'
  const m = llmModels.value.find(x => x.id === selectedLlmModelId.value)
  return m?.displayName || (llmModels.value.length ? '选择模型' : '默认模型')
})

function onLlmModelChange(id: number | string) {
  const v = Number(id)
  if (!v) return
  selectedLlmModelId.value = v
  localStorage.setItem('kg_llm_model_id', String(v))
}

async function loadLlmModels() {
  llmLoading.value = true
  try {
    const res = await fetch('/api/v1/chat/llm-models', { credentials: 'include' })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    const json = await res.json()
    // 兼容两种返回：裸数组 或 { code, data: [...] } 包装
    const raw = Array.isArray(json) ? json : (json?.data ?? [])
    const list: LlmModel[] = (Array.isArray(raw) ? raw : []) as LlmModel[]
    if (list.length) {
      llmModels.value = list
      const saved = Number(localStorage.getItem('kg_llm_model_id') || '')
      const fallback = list.find(m => m.modelName === 'deepseek-chat')?.id || list[0].id
      const initial = list.some(m => m.id === saved) ? saved : fallback
      selectedLlmModelId.value = initial
      if (!saved || initial !== saved) {
        localStorage.setItem('kg_llm_model_id', String(initial))
      }
    }
  } catch (e) {
    // 失败：置空并提示（发送请求仍按后端默认模型走，不阻塞）
    llmModels.value = []
    console.warn('[KGraph] LLM 模型清单加载失败:', e)
  } finally {
    llmLoading.value = false
  }
}

function selectLlmModel(id: number) {
  selectedLlmModelId.value = id
  localStorage.setItem('kg_llm_model_id', String(id))
}
const messagesRef = ref<HTMLElement>()
const sessionId = ref<string>()

const currentSession = computed(() => sessions.value[currentSessionIndex.value])

const canSend = computed(() => inputText.value.trim().length > 0 && selectedModelId.value !== undefined)

// ========== 打字机调度器（全局唯一timer，避免重建导致抖动） ==========
let typewriterTimer: number | null = null
const TYPE_SPEED = 12 // 每个tick消费的字符数（中英文自适应，偏大=更快）
const TICK_MS = 16   // ≈ 60fps

function startTypewriter() {
  if (typewriterTimer !== null) return
  const tick = () => {
    let anyBusy = false
    for (const m of messages.value) {
      if (m.role !== 'ai') continue

      // thinking 消费
      if (m.thinkingBuffer.length > 0) {
        const take = Math.min(TYPE_SPEED, m.thinkingBuffer.length)
        const chunk = m.thinkingBuffer.slice(0, take)
        m.thinkingBuffer = m.thinkingBuffer.slice(take)
        m.displayThinking += chunk
        anyBusy = true
      } else if (m.streaming === false && !m.thinkDone && m.displayThinking.length >= (m.thinking || '').length) {
        m.thinkDone = true
        m.thinkSeconds = Math.max(1, Math.round((Date.now() - m.thinkStartAt) / 1000))
      }

      // answer 消费（思考完全结束前不推答案，避免视觉抢跑）
      if (m.contentBuffer.length > 0 && (m.thinkDone || !m.displayThinking)) {
        const take = Math.min(TYPE_SPEED * 2, m.contentBuffer.length)
        const chunk = m.contentBuffer.slice(0, take)
        m.contentBuffer = m.contentBuffer.slice(take)
        m.displayContent += chunk
        anyBusy = true
      } else if (m.streaming === false && !m.answerDone && m.displayContent.length >= (m.content || '').length) {
        m.answerDone = true
      }
    }
    if (anyBusy) {
      scrollToBottom(false)
    }
  }
  typewriterTimer = window.setInterval(tick, TICK_MS)
}

function stopTypewriter() {
  if (typewriterTimer !== null) {
    clearInterval(typewriterTimer)
    typewriterTimer = null
  }
}

function flushTypewriterFor(msg: Message) {
  // 先把缓冲刷到 display（非流式兜底）
  if (msg.thinkingBuffer) {
    msg.displayThinking += msg.thinkingBuffer
    msg.thinkingBuffer = ''
  }
  if (msg.contentBuffer) {
    msg.displayContent += msg.contentBuffer
    msg.contentBuffer = ''
  }
  // 无工具调用的直答场景：模型回答被流式归为 thinking → 迁移到正式回答区显示
  if (msg.role === 'ai' && msg.thinking && !msg.content && msg.toolCalls.length === 0) {
    const thinkText = msg.displayThinking || msg.thinking
    if (thinkText) {
      msg.content = thinkText
      msg.displayContent = thinkText
      msg.thinking = ''
      msg.displayThinking = ''
    }
  }
  // 刷完后立即标记阶段完成，确保UI状态同步
  msg.thinkDone = true
  if (!msg.thinkSeconds) {
    msg.thinkSeconds = Math.max(1, Math.round((Date.now() - (msg.thinkStartAt || Date.now())) / 1000))
  }
  msg.answerDone = true
}

// ========== 工具函数 ==========
let msgIdSeq = 0

function createEmptyMessage(role: 'user' | 'ai', content = ''): Message {
  return {
    id: `msg-${++msgIdSeq}`,
    role,
    content,
    thinking: '',
    toolCalls: [],
    thinkCollapsed: false, // AI首条思考默认展开
    streaming: false,
    contentBuffer: '',
    thinkingBuffer: '',
    displayContent: content,
    displayThinking: '',
    thinkDone: !content,
    answerDone: !content,
    thinkSeconds: 0,
    thinkStartAt: 0,
    derivations: [],
    awaitingConfirm: false,
    derivationDecisions: [],
  }
}

function addMessage(role: 'user' | 'ai', content = ''): Message {
  messages.value.push(createEmptyMessage(role, content))
  scrollToBottom()
  // 返回数组中的响应式对象（不能返回 push 进去的原始对象，否则后续修改不会触发视图更新）
  return messages.value[messages.value.length - 1]
}

function scrollToBottom(smooth = true) {
  nextTick(() => {
    const el = messagesRef.value
    if (!el) return
    try {
      if (smooth) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' as ScrollBehavior })
      else el.scrollTop = el.scrollHeight
    } catch {
      el.scrollTop = el.scrollHeight
    }
  })
}

function renderMarkdown(text: string): string {
  if (!text) return ''
  try {
    return marked.parse(text, { breaks: true, gfm: true }) as string
  } catch {
    return text.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]!).replace(/\n/g, '<br>')
  }
}

function formatJson(input: string): string {
  if (!input) return ''
  try {
    const obj = JSON.parse(input)
    return JSON.stringify(obj, null, 2)
  } catch {
    return input
  }
}

function isTotallyEmpty(msg: Message): boolean {
  return !msg.displayThinking && !msg.displayContent && msg.toolCalls.length === 0
}

// ========== 业务：加载模型列表 ==========
async function loadModels() {
  try {
    const res = await projectApi.list({ pageNum: 1, pageSize: 50 })
    const records = res.data?.records || res.data?.list || res.data || []
    const projects = Array.isArray(records) ? records : []

    const opts: { label: string; value: number }[] = []
    for (const p of projects) {
      try {
        const mRes = await modelApi.list(p.id)
        const models = mRes.data?.records || mRes.data?.list || mRes.data || []
        const list = Array.isArray(models) ? models : []
        for (const m of list) {
          opts.push({
            label: `${p.projectName} / ${m.modelName}`,
            value: m.id,
          })
        }
      } catch { /* skip */ }
    }
    modelOptions.value = opts
    // 恢复上次选择的图谱模型（页面刷新/切换菜单返回后不丢失），无效则回退第一个
    if (opts.length && selectedModelId.value === undefined) {
      const saved = Number(localStorage.getItem('kg_chat_model_id') || '')
      selectedModelId.value = opts.some(o => o.value === saved) ? saved : opts[0].value
    }
  } catch (e) {
    console.error('加载模型列表失败', e)
  }
}

function onModelChange() {
  // 持久化图谱模型选择，刷新/重进页面后自动恢复
  if (selectedModelId.value !== undefined) {
    localStorage.setItem('kg_chat_model_id', String(selectedModelId.value))
  }
}
// ========== 会话管理 ==========
async function createSession(): Promise<string | undefined> {
  try {
    const res = await fetch('/api/v1/chat/session/create', { method: 'POST', credentials: 'include' })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    return data.sessionId
  } catch (e) {
    console.error('创建会话失败', e)
  }
}

// 将当前 messages 浅拷贝保存到当前 session（断开引用，避免互相干扰）
function saveMessagesToSession() {
  const session = sessions.value[currentSessionIndex.value]
  if (session) {
    session.messages = [...messages.value]
  }
}

async function newChat() {
  // 仅当当前会话有消息时才保存（避免把空会话写入列表）
  if (messages.value.length > 0) {
    saveMessagesToSession()
  }
  // 已处于「待定新会话」（未发送过任何内容）→ 直接复用，不重复创建后端会话
  if (currentSessionIndex.value === -1 && messages.value.length === 0 && sessionId.value) return
  const sid = await createSession()
  if (sid === undefined) return
  // DeepSeek 式交互：新会话不立即出现在左侧列表，发出首条消息时才插入并以其为标题
  currentSessionIndex.value = -1
  messages.value = []
  sessionId.value = sid
}

async function switchSession(index: number) {
  if (index === currentSessionIndex.value || sending.value) return
  // 保存当前会话消息（浅拷贝）
  saveMessagesToSession()
  // 切换到目标会话
  currentSessionIndex.value = index
  const target = sessions.value[index]
  sessionId.value = target.sessionId
  // 若本地已有消息缓存则直接展示，否则从后端加载历史消息
  if (target.messages && target.messages.length > 0) {
    messages.value = [...target.messages]
  } else {
    await loadSessionMessages(target)
  }
  await nextTick()
  scrollToBottom()
}

// 从后端加载会话的完整历史消息（切换页面后恢复对话）
async function loadSessionMessages(session: ChatSession) {
  try {
    const res = await fetch(`/api/v1/chat/session/${session.sessionId}/messages`, { credentials: 'include' })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    const list: { role: string; content: string; toolCalls?: any[] }[] = data.messages || []
    session.messages = list.map(m => {
      const msg = createEmptyMessage(m.role === 'user' ? 'user' : 'ai', m.content)
      // 历史消息合并工具调用信息：挂到对应的 ai 消息上，复用现有 toolcall-list 卡片渲染
      if (m.role === 'ai' && Array.isArray(m.toolCalls) && m.toolCalls.length) {
        msg.toolCalls = m.toolCalls.map((tc: any) => ({
          tool: tc.tool || '工具',
          input: tc.input || '',
          output: tc.output || '',
          status: tc.status === 'running' ? 'running' : 'done',
          collapsed: true,
          startedAt: 0,
          durationMs: tc.durationMs || 0,
        }))
      }
      return msg
    })
    messages.value = [...session.messages]
  } catch (e) {
    console.error('加载会话消息失败', e)
  }
}

// 加载当前用户的历史会话列表（进入智能问答页面时自动调用）
async function loadHistorySessions() {
  try {
    const res = await fetch('/api/v1/chat/session/list', { credentials: 'include' })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    const list: any[] = data.sessions || []
    // 按最近活跃时间倒序转为会话项（标题优先用后端 AI 生成的 title，没有才回退为第一条消息截断）
    sessions.value = list.map(s => {
      const aiTitle = String(s.title || '').trim()
      const first = String(s.firstMessage || '').trim()
      const fallback = first.length > 24 ? first.slice(0, 24) + '…' : (first || '新的对话')
      const rawTitle = aiTitle || fallback
      // 防御性视觉截断：无论来源，侧边栏最多显示 24 字，超长加省略（仅展示，不修改存储）
      const title = rawTitle.length > 24 ? rawTitle.slice(0, 24) + '…' : rawTitle
      return {
        sessionId: s.sessionId,
        title,
        messages: [],
        createdAt: s.createdAt ? new Date(s.createdAt).getTime() : Date.now(),
      }
    })
    // 默认选中最近的一个会话并加载其消息
    if (sessions.value.length > 0) {
      currentSessionIndex.value = 0
      sessionId.value = sessions.value[0].sessionId
      await loadSessionMessages(sessions.value[0])
    } else {
      // 无历史会话则新建
      await newChat()
    }
  } catch (e) {
    console.error('加载历史会话失败', e)
    await newChat()
  }
}

// 删除会话（清除 Redis + MySQL 逻辑删除）
async function deleteSession(index: number) {
  const target = sessions.value[index]
  if (!target) return
  try {
    const res = await fetch(`/api/v1/chat/session/${target.sessionId}`, { method: 'DELETE', credentials: 'include' })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
  } catch (e) {
    console.error('删除会话失败', e)
    ElMessage.error('删除会话失败')
    return
  }
  // 从列表移除
  sessions.value.splice(index, 1)
  // 若删除的是当前会话，则切换到其他会话或新建
  if (index === currentSessionIndex.value) {
    if (sessions.value.length > 0) {
      currentSessionIndex.value = 0
      sessionId.value = sessions.value[0].sessionId
      if (sessions.value[0].messages?.length) {
        messages.value = [...sessions.value[0].messages]
      } else {
        await loadSessionMessages(sessions.value[0])
      }
    } else {
      await newChat()
    }
  } else if (index < currentSessionIndex.value) {
    currentSessionIndex.value--
  }
  ElMessage.success('会话已删除')
}

// ========== 业务：发送消息 + SSE 流式解析 ==========
// 收尾一条 AI 消息：停止 streaming、flush 缓冲、恢复输入框（幂等由调用方保证）
function settleAiMessage(aiMsg: Message) {
  aiMsg.streaming = false
  const safeTimeout = window.setTimeout(() => {
    flushTypewriterFor(aiMsg)
    sending.value = false
    scrollToBottom()
  }, 1500)
  const startedAt = Date.now()
  const flushWait = window.setInterval(() => {
    const noBuffer = !aiMsg.contentBuffer && !aiMsg.thinkingBuffer
    if (noBuffer) {
      clearTimeout(safeTimeout)
      clearInterval(flushWait)
      flushTypewriterFor(aiMsg)
      sending.value = false
      scrollToBottom()
    } else if (Date.now() - startedAt > 1200) {
      // 已等 1.2s 还有残余缓冲 → 强制flush等safeTimeout兜底
    }
  }, 60)
}

async function sendMessage(text?: string) {
  const msg = (text ?? inputText.value).trim()
  if (!msg) return
  if (!selectedModelId.value) {
    ElMessage.warning('请先选择知识图谱模型')
    return
  }

  inputText.value = ''
  sending.value = true
  startTypewriter()

  // 新一轮提问：放弃尚未提交的确认（本次输入会覆盖后端中断态，卡片已无法恢复）
  messages.value.forEach(m => { if (m.awaitingConfirm) m.awaitingConfirm = false })

  // 用户消息
  addMessage('user', msg)
  // 首条消息：把「待定新会话」正式插入左侧列表（DeepSeek 式），标题先用首条消息截断
  if (!currentSession.value) {
    sessions.value.unshift({
      sessionId: sessionId.value || `local-${Date.now()}`,
      title: msg.length > 24 ? msg.slice(0, 24) + '…' : msg,
      messages: [],
      createdAt: Date.now(),
    })
    currentSessionIndex.value = 0
  } else if (currentSession.value.title === '新的对话') {
    currentSession.value.title = msg.length > 24 ? msg.slice(0, 24) + '…' : msg
  }

  // AI 占位消息
  const aiMsg = addMessage('ai')
  aiMsg.streaming = true
  aiMsg.thinkStartAt = Date.now()

  // 本轮收尾（done 事件到达立即执行；流异常关闭时由 finally 兜底，幂等只执行一次）
  let roundFinished = false
  let interrupted = false
  const finishRound = () => {
    if (roundFinished) return
    roundFinished = true
    settleAiMessage(aiMsg)
  }

  try {
    const response = await fetch('/api/v1/chat/agent/stream', {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream',
      },
      body: JSON.stringify({
        message: msg,
        modelId: selectedModelId.value,
        sessionId: sessionId.value,
        llmModelId: selectedLlmModelId.value,
      }),
    })

    if (!response.ok) throw new Error(`HTTP ${response.status}`)

    const reader = response.body?.getReader()
    if (!reader) throw new Error('浏览器不支持流式读取')

    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const rawLine of lines) {
        const line = rawLine.trimEnd()
        // 空行是 SSE 事件分隔符，跳过
        if (!line) continue
        // 兼容标准 SSE：data: {...}  以及 有些代理会原样透传 event: ...
        if (!line.startsWith('data:')) continue

        const payload = line.slice(5).trimStart()
        if (!payload || payload === '[DONE]') continue

        let event: any
        try { event = JSON.parse(payload) } catch { continue }

        switch (event.type) {
          case 'thinking': {
            const delta = event.content || ''
            if (delta) {
              aiMsg.thinking += delta
              aiMsg.thinkingBuffer += delta
            }
            scrollToBottom(false)
            break
          }
          case 'tool_call': {
            if (event.status === 'running') {
              aiMsg.toolCalls.push({
                tool: event.tool || '',
                input: event.input || '',
                output: '',
                status: 'running',
                collapsed: true, // 默认收起参数面板，更干净
                startedAt: Date.now(),
                durationMs: 0,
              })
            } else if (event.status === 'done') {
              const last = [...aiMsg.toolCalls].reverse().find(tc => tc.status === 'running')
              if (last) {
                last.output = event.output || ''
                last.status = 'done'
                last.durationMs = Math.max(80, Date.now() - last.startedAt)
              }
            }
            scrollToBottom(false)
            break
          }
          case 'answer': {
            const delta = event.content || ''
            if (delta) {
              aiMsg.content += delta
              aiMsg.contentBuffer += delta
            }
            scrollToBottom(false)
            break
          }
          case 'error': {
            const errMsg = `\n\n⚠️ 请求出错：${event.message || '未知错误'}`
            aiMsg.content += errMsg
            aiMsg.contentBuffer += errMsg
            break
          }
          case 'interrupt': {
            // 规则推理产出推导关系候选 → 暂停等待用户确认（不结束本轮）
            aiMsg.derivations = Array.isArray(event.candidates) ? event.candidates : []
            aiMsg.derivationDecisions = aiMsg.derivations.map(() => null)
            aiMsg.awaitingConfirm = true
            interrupted = true
            // 进入等待确认状态：解除发送锁，避免输入框与会话切换被永久禁用
            aiMsg.streaming = false
            sending.value = false
            scrollToBottom(false)
            break
          }
          case 'title': {
            // 首轮完成后后端补发的 AI 会话标题（在 done 之后到达）。按 sessionId 精准匹配——
            // 用户此时可能已切换/新建了别的会话，不能盲目更新"当前会话"的标题
            const newTitle = String(event.title || '').trim()
            const titleSid = String(event.sessionId || '')
            if (newTitle) {
              const target = sessions.value.find(s => s.sessionId === titleSid)
                ?? (currentSessionIndex.value >= 0 ? sessions.value[currentSessionIndex.value] : undefined)
              if (target) target.title = newTitle
            }
            break
          }
          case 'done': {
            // ✅ 收到 done：立即结束本轮（恢复输入框），但不退出读取循环——
            // 后端 done 之后还会补发 AI 标题的 title 事件，流关闭时循环自然结束
            buffer = ''
            lines.length = 0
            finishRound()
            scrollToBottom(false)
            break
          }
          default:
            break
        }
      }
    }
  } catch (e: any) {
    const err = `网络错误：${e?.message || String(e)}`
    aiMsg.content += err
    aiMsg.contentBuffer += err
  } finally {
    // 命中 interrupt 时流已结束但本轮未完成，等待用户确认后由 resumeStream 收尾
    if (interrupted) return
    // 兜底：未收到 done（网络异常/连接断开）也要收尾；正常路径下 done 已处理过，幂等跳过
    finishRound()
  }
}

// 用户对推导关系候选做出确认/拒绝后，恢复被 interrupt 暂停的流式回答
async function resumeStream(aiMsg: Message, decisions: boolean[]) {
  aiMsg.awaitingConfirm = false
  sending.value = true
  let finished = false
  const finish = () => {
    if (finished) return
    finished = true
    settleAiMessage(aiMsg)
  }

  try {
    const response = await fetch('/api/v1/chat/agent/resume', {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream',
      },
      body: JSON.stringify({
        sessionId: sessionId.value,
        modelId: selectedModelId.value,
        llmModelId: selectedLlmModelId.value,
        userId: 0,
        decisions,
      }),
    })

    if (!response.ok) throw new Error(`HTTP ${response.status}`)

    const reader = response.body?.getReader()
    if (!reader) throw new Error('浏览器不支持流式读取')

    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const rawLine of lines) {
        const line = rawLine.trimEnd()
        if (!line || !line.startsWith('data:')) continue
        const payload = line.slice(5).trimStart()
        if (!payload || payload === '[DONE]') continue
        let event: any
        try { event = JSON.parse(payload) } catch { continue }

        switch (event.type) {
          case 'answer': {
            const delta = event.content || ''
            if (delta) {
              aiMsg.content += delta
              aiMsg.contentBuffer += delta
            }
            scrollToBottom(false)
            break
          }
          case 'error': {
            const errMsg = `\n\n⚠️ 请求出错：${event.message || '未知错误'}`
            aiMsg.content += errMsg
            aiMsg.contentBuffer += errMsg
            break
          }
          case 'interrupt': {
            // 恢复阶段模型再次触发规则推理 → 重新进入等待确认，卡片需再次出现
            aiMsg.derivations = Array.isArray(event.candidates) ? event.candidates : []
            aiMsg.derivationDecisions = aiMsg.derivations.map(() => null)
            aiMsg.awaitingConfirm = true
            aiMsg.streaming = false
            sending.value = false
            scrollToBottom(false)
            break
          }
          case 'title': {
            const newTitle = String(event.title || '').trim()
            const titleSid = String(event.sessionId || '')
            if (newTitle) {
              const target = sessions.value.find(s => s.sessionId === titleSid)
                ?? (currentSessionIndex.value >= 0 ? sessions.value[currentSessionIndex.value] : undefined)
              if (target) target.title = newTitle
            }
            break
          }
          case 'done': {
            buffer = ''
            lines.length = 0
            finish()
            scrollToBottom(false)
            break
          }
          default:
            break
        }
      }
    }
  } catch (e: any) {
    const err = `网络错误：${e?.message || String(e)}`
    aiMsg.content += err
    aiMsg.contentBuffer += err
    // 提交失败：恢复等待确认状态并保留已选结果，允许用户重试
    if (aiMsg.derivations.length > 0) {
      aiMsg.awaitingConfirm = true
    }
  } finally {
    finish()
  }
}

function setDerivationDecision(aiMsg: Message, index: number, decision: boolean) {
  aiMsg.derivationDecisions[index] = decision
}

function allDerivationsDecided(aiMsg: Message): boolean {
  return aiMsg.derivations.length > 0 && aiMsg.derivationDecisions.every(d => d !== null)
}

function decisionCount(aiMsg: Message, val: boolean): number {
  return aiMsg.derivationDecisions.filter(d => d === val).length
}

function pendingCount(aiMsg: Message): number {
  return aiMsg.derivationDecisions.filter(d => d === null).length
}

function confidenceLabel(d: DerivationCandidate): string {
  return d.confidence != null ? Math.round(d.confidence * 100) + '%' : ''
}

function ruleSourceLabel(d: DerivationCandidate): string {
  return d.rule_name || (d.rule_id != null ? '规则 #' + d.rule_id : '规则推理')
}

function submitDerivations(aiMsg: Message) {
  if (aiMsg.derivationDecisions.some(d => d === null)) {
    ElMessage.warning('请先对每条推导关系做出接受或拒绝')
    return
  }
  resumeStream(aiMsg, aiMsg.derivationDecisions as boolean[])
}

// 人工审核卡片分页：每页 3 条
const CONFIRM_PAGE_SIZE = 3
const confirmPage = ref(1)

// 当前等待确认的消息：从末尾向前找处于等待确认状态的 AI 消息
const pendingConfirmMsg = computed(() => {
  for (let i = messages.value.length - 1; i >= 0; i--) {
    const m = messages.value[i]
    if (m.role === 'ai' && m.awaitingConfirm && m.derivations.length > 0) return m
  }
  return undefined
})

const confirmTotalPages = computed(() => {
  const total = pendingConfirmMsg.value?.derivations.length || 0
  return Math.max(1, Math.ceil(total / CONFIRM_PAGE_SIZE))
})

const pagedConfirmItems = computed(() => {
  const list = pendingConfirmMsg.value?.derivations || []
  const start = (confirmPage.value - 1) * CONFIRM_PAGE_SIZE
  return list.slice(start, start + CONFIRM_PAGE_SIZE).map((d, i) => ({
    d,
    index: start + i,
  }))
})

const confirmCollapsed = ref(false)
watch(pendingConfirmMsg, (val) => {
  if (val) {
    confirmCollapsed.value = false
    confirmPage.value = 1
  }
})
watch(confirmTotalPages, (total) => {
  if (confirmPage.value > total) confirmPage.value = total
})

function decideAll(aiMsg: Message, decision: boolean) {
  aiMsg.derivationDecisions = aiMsg.derivations.map(() => decision)
}

// ========== 生命周期 ==========
onMounted(() => {
  loadLlmModels()
  loadModels()
  // 进入页面自动加载当前用户的历史会话（用户间隔离）
  loadHistorySessions()
  startTypewriter()
})

onBeforeUnmount(() => {
  stopTypewriter()
})

// 监听消息流，只要有新消息或缓冲内容变化就一直跑着typewriter
watch(
  () => messages.value.map(m => `${m.id}:${m.streaming ? 's' : 'e'}:${m.thinkingBuffer.length}:${m.contentBuffer.length}`).join('|'),
  () => {
    startTypewriter()
  },
)
</script>

<!-- ==================== 样式：DeepSeek 极简风格 ==================== -->
<style scoped>
.chat-page {
  display: flex;
  height: calc(100vh - 60px);
  background: #FFFFFF;
  color: #1f2937;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", Helvetica, Arial, sans-serif;
}

/* ============ 左侧边栏（浅色系） ============ */
.chat-sidebar {
  width: 260px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #f7f8fa;
  color: #4b5563;
  border-right: 1px solid #ebecef;
}

.sidebar-header { padding: 16px; }
.new-chat-btn {
  display: flex !important;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  width: 100%;
  height: 38px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid #e3e5ea;
  color: #1f2937;
  font-size: 14px;
  font-weight: 500;
  transition: all .15s ease;
}
.new-chat-btn:hover {
  background: #f0f3f9;
  border-color: #d6dbe6;
}
.btn-icon { opacity: .92; }

.sidebar-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 10px 10px;
}
.session-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 9px;
  margin-bottom: 2px;
  cursor: pointer;
  color: #4b5563;
  transition: background .15s;
}
.session-item:hover { background: #eef0f3; color: #1f2937; }
.session-item.current {
  background: #e8edff;
  color: #1e3a8a;
  font-weight: 500;
}
.session-dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: #4F6BFF;
  flex-shrink: 0;
  box-shadow: 0 0 0 3px rgba(79,107,255,0.14);
}
.session-title {
  flex: 1;
  font-size: 13.5px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.session-delete {
  display: none;
  align-items: center;
  justify-content: center;
  width: 20px; height: 20px;
  border-radius: 5px;
  color: #9ca3af;
  flex-shrink: 0;
  transition: background .15s, color .15s;
}
.session-item:hover .session-delete { display: flex; }
.session-delete:hover { background: #fee2e2; color: #ef4444; }

.empty-sessions {
  margin-top: 40px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: #9ca3af;
  font-size: 13px;
  opacity: .9;
}

.sidebar-footer { padding: 14px 16px 18px; border-top: 1px solid #ebecef; }
.footer-brand {
  display: flex; align-items: center; gap: 8px;
  font-size: 12.5px; color: #6b7280;
}
.brand-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: linear-gradient(135deg, #4F6BFF, #8B5CF6);
}

/* ============ 主对话区 ============ */
.chat-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: #ffffff;
  position: relative;
}

/* 顶部模型栏 */
.chat-header {
  height: 56px;
  border-bottom: 1px solid #f0f1f3;
  display: flex;
  align-items: center;
  flex-shrink: 0;
}
.header-inner {
  width: 100%;
  max-width: 860px;
  margin: 0 auto;
  padding: 0 28px;
  display: flex;
  align-items: center;
  gap: 14px;
}
.model-select-wrapper {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 10px 5px 12px;
  border-radius: 10px;
  transition: background .15s;
}
.model-select-wrapper:hover { background: #f7f8fa; }
.model-icon { color: #4F6BFF; flex-shrink: 0; }
.model-select {
  width: 280px;
  --el-select-input-font-size: 14px;
}
.model-select :deep(.el-select__wrapper) {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
}
.model-select :deep(.el-select__placeholder) { color: #9ca3af; }
.model-select :deep(.el-select__selection) { font-weight: 500; color: #1f2937; }
.header-hint { color: #9ca3af; font-size: 13px; }

/* 消息区 */
.chat-messages {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  scroll-behavior: smooth;
  -webkit-overflow-scrolling: touch;
}

/* ====== 空态欢迎页 ====== */
.chat-empty {
  max-width: 760px;
  margin: 0 auto;
  padding: 72px 28px 40px;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.empty-logo { margin-bottom: 20px; filter: drop-shadow(0 6px 18px rgba(79,107,255,0.22)); }
.empty-title {
  font-size: 28px;
  font-weight: 700;
  letter-spacing: -0.01em;
  margin: 0 0 10px;
  color: #0f172a;
  text-align: center;
}
.empty-subtitle {
  margin: 0 0 32px;
  color: #6b7280;
  font-size: 14.5px;
  line-height: 1.7;
  text-align: center;
}
.quick-grid {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.quick-card {
  border: 1px solid #eceef1;
  background: #fafbfc;
  border-radius: 14px;
  padding: 15px 16px 15px 14px;
  cursor: pointer;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  transition: all .18s ease;
}
.quick-card:hover {
  border-color: #d8dcff;
  background: #fff;
  transform: translateY(-1px);
  box-shadow: 0 8px 24px -10px rgba(79,107,255,0.28);
}
.quick-icon {
  width: 32px; height: 32px;
  border-radius: 9px;
  flex-shrink: 0;
  background: linear-gradient(135deg, #eef1ff, #f4efff);
  color: #4F6BFF;
  display: flex; align-items: center; justify-content: center;
}
.quick-text { flex: 1; min-width: 0; }
.quick-title {
  font-size: 13.5px; font-weight: 600; color: #111827;
  margin-bottom: 4px; line-height: 1.5;
}
.quick-desc { font-size: 12px; color: #6b7280; line-height: 1.5; }
.quick-arrow {
  color: #c4c9d1; flex-shrink: 0;
  transition: all .18s;
  display: flex; align-items: center; justify-content: center;
  margin-top: 4px;
}
.quick-card:hover .quick-arrow { color: #4F6BFF; transform: translateX(2px); }

/* ====== 消息流 ====== */
.messages-flow {
  padding: 28px 0 12px;
  max-width: 860px;
  margin: 0 auto;
}
.msg-row {
  display: flex;
  gap: 14px;
  padding: 18px 28px;
  max-width: 100%;
  position: relative;
}
.msg-row.user {
  justify-content: flex-end;
  align-items: flex-start;
}
.msg-row.ai {
  justify-content: flex-start;
  align-items: flex-start;
}

/* 用户气泡（浅色底，DeepSeek 风格） */
.user-bubble { max-width: 72%; }
.user-text {
  background: #f3f4f6;
  color: #1f2937;
  padding: 10px 16px;
  border-radius: 12px;
  font-size: 14.5px;
  line-height: 1.65;
  word-break: break-word;
  white-space: pre-wrap;
}

/* AI 消息主体 */
.ai-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 2px;
}

/* ============ 思考卡片 ============ */
.think-card {
  border: 1px solid #eceef1;
  background: #fafbfc;
  border-radius: 12px;
  overflow: hidden;
  transition: all .18s ease;
  max-width: 100%;
}
.think-card.collapsed { border-radius: 10px; }
.think-card.active {
  background: linear-gradient(180deg, #fafbff 0%, #ffffff 100%);
  border-color: #e1e5ff;
}

.think-trigger {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: transparent;
  border: none;
  cursor: pointer;
  font: inherit;
  text-align: left;
}
.think-indicator {
  width: 18px; height: 18px;
  display: flex; align-items: center; justify-content: center;
}
.think-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: linear-gradient(135deg, #10b981, #059669);
  box-shadow: 0 0 0 4px rgba(16,185,129,0.12);
  transition: all .2s;
}
.think-dot.pulse {
  background: linear-gradient(135deg, #4F6BFF, #8B5CF6);
  box-shadow: 0 0 0 4px rgba(79,107,255,0.15);
  animation: think-pulse 1.2s ease-in-out infinite;
}
@keyframes think-pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(0.85); opacity: .75; }
}
.think-label {
  flex: 1;
  font-size: 13px;
  color: #374151;
  display: flex; align-items: baseline; gap: 6px;
}
.think-label b { color: #111827; font-weight: 600; }
.think-chevron {
  color: #9ca3af;
  transition: transform .2s ease;
}
.think-chevron.flip { transform: rotate(180deg); }

.think-panel {
  padding: 0 14px 14px;
  border-top: 1px dashed #e5e7eb;
  margin-top: -1px;
}
.think-content {
  padding: 12px 0 2px;
  color: #4b5563;
  font-size: 13.5px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: "PingFang SC", "Microsoft YaHei", ui-sans-serif, system-ui, sans-serif;
}

/* ============ 工具调用 ============ */
.toolcall-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.tc-item {
  border: 1px solid #eceef1;
  background: #ffffff;
  border-radius: 10px;
  overflow: hidden;
}
.tc-item.running { border-color: #dbeafe; background: #f8faff; }
.tc-item.done { border-color: #e6f5ee; background: #f8fdfa; }

.tc-head {
  width: 100%;
  padding: 9px 12px;
  background: transparent;
  border: none;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  font: inherit;
  text-align: left;
}
.tc-status-icon {
  width: 18px; height: 18px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
}
.tc-item.running .tc-status-icon { color: #2563eb; }
.tc-item.done .tc-status-icon { color: #059669; }

.spin { animation: spin 1s linear infinite; }
.spin-slow { animation: spin 1.4s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.tc-name {
  flex: 1;
  font-size: 13px;
  font-weight: 500;
  color: #111827;
}
.tc-meta { color: #6b7280; font-size: 12px; font-variant-numeric: tabular-nums; }
.tc-chevron {
  color: #9ca3af;
  transition: transform .2s ease;
}
.tc-chevron.open { transform: rotate(180deg); }

.tc-panel {
  padding: 2px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.tc-section-title {
  font-size: 11.5px;
  color: #9ca3af;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  margin: 6px 0 4px;
}
.tc-pre {
  margin: 0;
  padding: 10px 12px;
  background: #0b1020;
  color: #d1d5db;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 180px;
  overflow-y: auto;
}

/* ============ 正式回答内容 ============ */
.answer-content {
  margin-top: 2px;
  font-size: 15px;
  line-height: 1.82;
  color: #0f172a;
  word-break: break-word;
  position: relative;
  padding-right: 6px;
}
.answer-content :deep(p) { margin: 0 0 10px; }
.answer-content :deep(p:last-child) { margin-bottom: 0; }
.answer-content :deep(h1),
.answer-content :deep(h2),
.answer-content :deep(h3) { margin: 16px 0 8px; color: #0f172a; line-height: 1.4; letter-spacing: -0.01em; }
.answer-content :deep(h2) { font-size: 17.5px; font-weight: 700; }
.answer-content :deep(h3) { font-size: 15.5px; font-weight: 600; }

.answer-content :deep(ul),
.answer-content :deep(ol) {
  margin: 0 0 10px;
  padding-left: 22px;
}
.answer-content :deep(li) { margin: 3px 0; line-height: 1.75; }
.answer-content :deep(ul li::marker) { color: #4F6BFF; }

.answer-content :deep(strong) { color: #0f172a; font-weight: 700; }
.answer-content :deep(em) { color: #4F6BFF; font-style: normal; font-weight: 500; }

/* 表格 */
.answer-content :deep(table) {
  border-collapse: separate;
  border-spacing: 0;
  width: 100%;
  margin: 10px 0 14px;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #eceef1;
  font-size: 13.5px;
}
.answer-content :deep(th) {
  background: #f7f8fa;
  color: #374151;
  font-weight: 600;
  text-align: left;
  padding: 9px 14px;
  border-bottom: 1px solid #eceef1;
}
.answer-content :deep(td) {
  padding: 8px 14px;
  border-bottom: 1px solid #f3f4f6;
  color: #374151;
}
.answer-content :deep(tr:last-child td) { border-bottom: none; }

/* 内联 code */
.answer-content :deep(code) {
  background: #f3f4f6;
  color: #dc2626;
  padding: 2px 6px;
  border-radius: 5px;
  font-size: 13px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
/* 代码块 */
.answer-content :deep(pre) {
  background: #0b1020;
  color: #e5e7eb;
  padding: 14px 16px;
  border-radius: 10px;
  overflow-x: auto;
  font-size: 13px;
  line-height: 1.65;
  margin: 10px 0 14px;
}
.answer-content :deep(pre code) {
  background: transparent;
  padding: 0;
  color: inherit;
  font-size: inherit;
}

/* 引用块 */
.answer-content :deep(blockquote) {
  margin: 10px 0;
  padding: 8px 14px;
  border-left: 3px solid #c7d2fe;
  background: #f5f3ff;
  color: #4338ca;
  border-radius: 0 8px 8px 0;
  font-size: 14px;
}

/* 闪烁光标（打字机效果） */
.caret {
  display: inline-block;
  width: 2px;
  height: 1em;
  vertical-align: -2px;
  margin-left: 1px;
  background: linear-gradient(135deg, #4F6BFF, #8B5CF6);
  border-radius: 1px;
  animation: caret-blink 1s step-end infinite;
}
.think-caret { height: 14px; vertical-align: -2px; background: #9ca3af; }
@keyframes caret-blink {
  0%, 50% { opacity: 1; }
  50.01%, 100% { opacity: 0; }
}

/* 初始小圆点 */
.first-dots {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 0;
}
.first-dots span {
  width: 6px; height: 6px; border-radius: 50%;
  background: #d1d5db;
  animation: dot-wave 1.2s infinite ease-in-out;
}
.first-dots span:nth-child(1) { animation-delay: -0.32s; background: #4F6BFF; }
.first-dots span:nth-child(2) { animation-delay: -0.16s; background: #6A5CFF; }
.first-dots span:nth-child(3) { animation-delay: 0s;     background: #8B5CF6; }
@keyframes dot-wave {
  0%, 80%, 100% { transform: translateY(0); opacity: .4; }
  40% { transform: translateY(-4px); opacity: 1; }
}

/* ============ 底部输入区 ============ */
.chat-footer {
  position: relative;
  z-index: 5;
  flex-shrink: 0;
  border-top: 1px solid #f0f1f3;
  background: #ffffff;
}
.footer-inner {
  max-width: 860px;
  margin: 0 auto;
  padding: 16px 28px 18px;
}
.input-shell {
  display: flex;
  flex-direction: column;
  padding: 16px 18px 10px;
  border: 1px solid #e5e7eb;
  border-radius: 18px;
  background: #ffffff;
  transition: all .18s ease;
}
.input-shell.focused {
  border-color: #c7d2fe;
  box-shadow: 0 0 0 5px rgba(79,107,255,0.08), 0 8px 24px -12px rgba(79,107,255,0.25);
  background: #fff;
}
.input-shell.sending { opacity: .85; }

.chat-input :deep(.el-textarea__inner) {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  resize: none;
  padding: 0 0 8px;
  font-size: 14.5px;
  line-height: 1.65;
  color: #111827;
  font-family: inherit;
  max-height: 200px;
}
.chat-input :deep(.el-textarea__inner::placeholder) {
  color: #9ca3af;
}

/* 底部工具条 */
.input-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 34px;
}
.tools-left { flex: 1; display: flex; align-items: center; gap: 10px; }
.tools-right { display: flex; align-items: center; gap: 14px; }

/* LLM 模型选择：纯文本 + 下拉箭头（Trae Work 风格） */
.llm-model-trigger {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 4px;
  color: #6b7280;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  user-select: none;
  transition: color .15s ease;
  border-radius: 6px;
}
.llm-model-trigger:hover {
  color: #374151;
  background: #f3f4f6;
}
.llm-trigger-caret {
  transition: transform .15s ease;
  flex-shrink: 0;
}

/* 发送按钮：方形紫底（Trae Work 风格） */
.send-btn {
  width: 34px; height: 34px;
  flex-shrink: 0;
  border-radius: 8px;
  border: none;
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, #4F46E5 0%, #6366F1 60%, #7C3AED 100%);
  color: #ffffff;
  transition: all .18s ease;
  box-shadow: 0 2px 6px -1px rgba(99,102,241,0.45);
}
.send-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 5px 12px -2px rgba(99,102,241,0.6);
}
.send-btn:disabled {
  background: #e5e7eb;
  color: #9ca3af;
  cursor: not-allowed;
  box-shadow: none;
}
.send-btn:active:not(:disabled) { transform: translateY(0); }

.footer-bottom {
  margin-top: 10px;
}
.disclaimer {
  text-align: center;
  color: #c4c9d1;
  font-size: 12px;
  margin: 0;
}

/* ============ 推导关系确认面板（浮于输入框上方） ============ */
.confirm-panel {
  position: absolute;
  left: 50%;
  bottom: calc(100% + 10px);
  transform: translateX(-50%);
  width: min(800px, calc(100% - 56px));
  background: #ffffff;
  border: 1px solid #e7e9ee;
  border-radius: 14px;
  box-shadow: 0 16px 48px -18px rgba(15, 23, 42, 0.28), 0 2px 8px rgba(15, 23, 42, 0.06);
  z-index: 30;
  animation: cp-in .2s cubic-bezier(.22, .61, .36, 1);
}
@keyframes cp-in {
  from { opacity: 0; transform: translate(-50%, 8px); }
  to { opacity: 1; transform: translate(-50%, 0); }
}

.cp-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px 0;
}
.cp-eyebrow {
  font-size: 12px;
  color: #9aa1ad;
}
.cp-close {
  border: none;
  background: none;
  padding: 2px 5px;
  border-radius: 6px;
  color: #c2c7d0;
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
  transition: all .15s ease;
}
.cp-close:hover { color: #6b7280; background: #f3f4f6; }

.cp-title {
  padding: 7px 18px 0;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.55;
  color: #191b1f;
}
.cp-subtitle {
  margin: 6px 18px 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: #9aa1ad;
}

.cp-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 14px 4px;
}
.cp-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 11px 12px;
  border: 1px solid #eef0f4;
  border-radius: 10px;
  background: #fafbfc;
  transition: border-color .15s ease, background .15s ease;
}
.cp-item.is-confirm { border-color: #cbe9dc; background: #f7fdfa; }
.cp-item.is-reject { border-color: #f0dcdc; background: #fdf9f9; }

.cp-index {
  width: 16px;
  flex-shrink: 0;
  font-size: 12px;
  line-height: 20px;
  color: #a8aeb9;
  font-variant-numeric: tabular-nums;
}
.cp-body { flex: 1; min-width: 0; }
.cp-triple {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13.5px;
  line-height: 1.5;
}
.cp-node { color: #1f2430; font-weight: 600; }
.cp-pred {
  padding: 1px 7px;
  border-radius: 5px;
  background: #eef1f6;
  color: #586070;
  font-size: 12px;
  font-weight: 500;
}
.cp-arrow { color: #b8bdc7; font-size: 12px; }
.cp-hint {
  margin-top: 5px;
  font-size: 12px;
  line-height: 1.55;
  color: #9aa1ad;
}
.cp-dot { margin: 0 4px; color: #d3d7de; }
.cp-facts {
  color: #aeb4be;
  display: -webkit-inline-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
  vertical-align: bottom;
  max-width: 100%;
}

.cp-decide { display: flex; gap: 6px; flex-shrink: 0; }
.cp-pill {
  border: 1px solid #e4e7ed;
  background: #ffffff;
  color: #6b7280;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  transition: all .15s ease;
}
.cp-pill:hover { border-color: #d3d8e0; color: #374151; }
.cp-pill:focus-visible,
.cp-btn:focus-visible,
.cp-close:focus-visible,
.cp-collapsed-bar:focus-visible {
  outline: 2px solid #4f6bff;
  outline-offset: 2px;
}
.cp-pill-yes.active { background: #0f9d70; border-color: #0f9d70; color: #ffffff; }
.cp-pill-no.active { background: #e5484d; border-color: #e5484d; color: #ffffff; }

.cp-pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 8px 18px 0;
}
.cp-page-btn {
  border: 1px solid #e4e7ed;
  background: #ffffff;
  color: #4b5563;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  transition: all .15s ease;
}
.cp-page-btn:hover:not(:disabled) { border-color: #d3d8e0; color: #1f2430; }
.cp-page-btn:disabled { color: #c2c7d0; cursor: not-allowed; background: #fafbfc; }
.cp-page-btn:focus-visible { outline: 2px solid #4f6bff; outline-offset: 2px; }
.cp-page-info {
  font-size: 12px;
  color: #6b7280;
  font-variant-numeric: tabular-nums;
}

.cp-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px 14px;
}
.cp-meta {
  font-size: 12.5px;
  color: #4b5563;
}
.cp-meta-dim { color: #a8aeb9; }
.cp-actions { display: flex; gap: 8px; }
.cp-btn {
  border: 1px solid transparent;
  border-radius: 8px;
  padding: 7px 16px;
  font-size: 13px;
  cursor: pointer;
  transition: all .15s ease;
}
.cp-btn-ghost { background: #f3f4f6; color: #4b5563; }
.cp-btn-ghost:hover { background: #e9ebef; }
.cp-btn-primary {
  min-width: 84px;
  background: linear-gradient(135deg, #4F46E5 0%, #6366F1 60%, #7C3AED 100%);
  color: #ffffff;
  font-weight: 600;
}
.cp-btn-primary:hover:not(:disabled) { filter: brightness(1.05); }
.cp-btn-primary:disabled { background: #e5e7eb; color: #9ca3af; cursor: not-allowed; }

.cp-collapsed-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 12px 18px;
  border: none;
  background: transparent;
  font-size: 13px;
  color: #4b5563;
  text-align: left;
  cursor: pointer;
  border-radius: 14px;
}
.cp-collapsed-bar:hover { background: #fafbfc; }
.cp-collapsed-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #f0a02c;
}
.cp-collapsed-action {
  margin-left: auto;
  font-size: 12.5px;
  font-weight: 600;
  color: #4f6bff;
}

@media (max-width: 880px) {
  .confirm-panel { width: calc(100% - 24px); }
  .cp-item { flex-wrap: wrap; }
  .cp-decide { margin-left: 26px; }
}

/* ============ 响应式 ============ */
@media (max-width: 880px) {
  .chat-sidebar { display: none; }
  .quick-grid { grid-template-columns: 1fr; }
  .msg-row { padding-left: 16px; padding-right: 16px; }
  .empty-title { font-size: 22px; }
  .user-bubble { max-width: 82%; }
}


</style>

<!-- LLM 模型下拉弹层（全局，el-dropdown 的 popper 不在 scoped 作用域内） -->
<style>
.llm-model-dropdown .el-dropdown-menu__item {
  font-size: 13px;
  color: #4b5563;
  padding: 8px 14px;
  line-height: 1.5;
}
.llm-model-dropdown .llm-dd-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.llm-model-dropdown .llm-dd-check {
  color: #6366F1;
  font-size: 12px;
}
.llm-model-dropdown .el-dropdown-menu__item.is-active {
  background: #eef2ff;
  color: #4f6bff;
  font-weight: 500;
}
.llm-model-dropdown .el-dropdown-menu__item:focus,
.llm-model-dropdown .el-dropdown-menu__item:not(.is-disabled):hover {
  background: #f3f4f6;
}
</style>
