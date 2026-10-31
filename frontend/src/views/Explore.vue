<template>
  <div class="explore-page">
    <!-- 顶部工具栏 -->
    <div class="explore-body">
      <!-- 左侧: 控制面板 -->
      <aside class="explore-left kg-card">
        <div class="panel-header">
          <span class="panel-title">控制面板</span>
        </div>
        <div class="left-body">
          <div class="control-group">
            <label class="control-label">选择模型</label>
            <el-select
              v-model="modelId"
              placeholder="选择图谱模型"
              filterable
              style="width: 100%"
              @change="onModelChange"
            >
              <el-option-group
                v-for="g in modelGrouped"
                :key="g.projectId"
                :label="g.projectName"
              >
                <el-option
                  v-for="m in g.models"
                  :key="m.id"
                  :label="m.modelName"
                  :value="m.id"
                />
              </el-option-group>
            </el-select>
          </div>

          <div class="control-group">
            <label class="control-label">搜索节点</label>
            <el-input
              v-model="keyword"
              placeholder="输入关键词搜索"
              clearable
              @keyup.enter="handleSearch"
              @clear="onKeywordClear"
            >
              <template #append>
                <el-button :icon="Search" @click="handleSearch" />
              </template>
            </el-input>
          </div>

          <div class="section-divider">
            <span class="section-divider-text">统计信息</span>
          </div>

          <div class="stat-list" v-if="stats">
            <div class="stat-item">
              <el-icon class="stat-icon stat-icon--node"><Coin /></el-icon>
              <span class="stat-label">节点数</span>
              <span class="stat-value">{{ stats.nodeCount ?? 0 }}</span>
            </div>
            <div class="stat-item">
              <el-icon class="stat-icon stat-icon--edge"><Connection /></el-icon>
              <span class="stat-label">关系数</span>
              <span class="stat-value">{{ stats.relationCount ?? 0 }}</span>
            </div>
          </div>

          <div ref="pieRef" class="pie-chart" v-if="hasTypeDist"></div>

          <el-empty v-if="!stats" description="选择模型后查看统计" :image-size="60" />

          <div class="section-divider">
            <span class="section-divider-text">操作提示</span>
          </div>
          <ul class="tips">
            <li>单击节点/关系：查看属性</li>
            <li>双击节点：展开邻居</li>
            <li>滚轮：缩放图谱</li>
            <li>拖拽：移动画布/节点</li>
          </ul>
        </div>
      </aside>

      <!-- 中间: 图谱可视化 -->
      <section class="explore-center kg-card">
        <div class="panel-header">
          <span class="panel-title">图谱可视化</span>
          <div class="panel-actions">
            <!-- 2D/3D 切换按钮（中间区域）—— 用 radio-button 组替代 segmented，兼容所有 EP 版本 -->
            <el-radio-group
              v-model="graphKind"
              size="small"
              style="margin-right: 8px"
              @change="onGraphKindChange"
            >
              <el-radio-button value="2d">2D</el-radio-button>
              <el-radio-button value="3d">3D</el-radio-button>
            </el-radio-group>
            <el-button size="small" :icon="Refresh" @click="reloadGraph">重新加载</el-button>
            <el-button size="small" :icon="FullScreen" @click="fitView">适应画布</el-button>
            <el-button
              size="small"
              :icon="Clock"
              :type="detailMode === 'timeline' ? 'primary' : 'default'"
              @click="toggleTimeline"
            >时间线</el-button>
          </div>
        </div>
        <div class="graph-wrap">
          <div class="graph-row">
            <div class="graph-main">
              <div ref="graphRef" class="graph-canvas" v-loading="graphLoading"></div>
              <el-empty v-if="!modelId" description="请先选择模型" class="graph-empty" />
            </div>
          </div>
          <!-- 底部时间轴：点击时间节点查看该时刻的图谱快照 -->
          <div class="time-axis" v-if="timeAxis.length">
            <div class="time-axis-track">
              <div class="time-axis-inner">
                <div class="time-axis-line"></div>
                <div
                  v-for="t in timeAxis"
                  :key="t"
                  class="time-axis-node"
                  :class="{ active: snapshotTime === t }"
                  @click="onTimePointClick(t)"
                  :title="`时间快照：${t}`"
                >
                  <div class="time-axis-dot"></div>
                  <div class="time-axis-label">{{ t }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 右侧详情面板：节点详情 / 时间线 互斥展示 -->
      <div class="explore-detail" :class="{ 'detail-collapsed': !selectedItem && detailMode !== 'timeline' }">
        <div class="detail-header">
          <span class="detail-title">{{ detailTitle }}</span>
          <el-button
            v-if="selectedItem || detailMode === 'timeline'"
            size="small"
            :icon="Close"
            link
            @click="clearSelection"
          />
        </div>
        <!-- 时间线模式 -->
        <div class="detail-body timeline-body" v-if="detailMode === 'timeline'">
          <!-- 时间快照过滤标识（时间轴联动） -->
          <div class="timeline-filter" v-if="timelineFilterTime">
            <span class="timeline-filter-label">时间快照：</span>
            <span class="timeline-filter-node">{{ timelineFilterTime }}</span>
            <el-button size="small" :icon="Close" link @click="clearTimelineFilter" />
          </div>
          <!-- 节点快照过滤标识 -->
          <div class="timeline-filter" v-if="timelineFilterNodeId">
            <span class="timeline-filter-label">节点快照：</span>
            <span class="timeline-filter-node">{{ timelineFilterNodeName }}</span>
            <el-button size="small" :icon="Close" link @click="clearTimelineFilter" />
          </div>
          <div v-loading="timelineLoading">
            <el-empty
              v-if="!filteredTimeline.length && !timelineLoading"
              description="暂无时间线数据"
              :image-size="60"
            />
            <div class="timeline-list" v-else>
              <div
                v-for="(ev, idx) in filteredTimeline"
                :key="ev.relationId || idx"
                class="timeline-item"
                :class="{ active: activeTimelineIdx === idx }"
                @click="onTimelineClick(ev, idx)"
              >
                <div class="timeline-dot" :style="{ background: getColorByType(ev.sourceType) }"></div>
                <div class="timeline-content">
                  <div class="timeline-time">{{ ev.time }}</div>
                  <div class="timeline-event">
                    <span class="ev-node" :style="{ color: getColorByType(ev.sourceType) }">{{ ev.sourceName }}</span>
                    <span class="ev-relation">{{ ev.relation }}</span>
                    <span class="ev-node" :style="{ color: getColorByType(ev.targetType) }">{{ ev.targetName }}</span>
                  </div>
                  <div class="timeline-evidence" v-if="ev.evidence">{{ ev.evidence }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <!-- 节点/关系详情模式 -->
        <div class="detail-body" v-else-if="selectedItem">
          <!-- 类型徽章 -->
          <div class="detail-section">
            <div class="detail-section-title">类型</div>
            <el-tag
              :color="selectedItem.color"
              effect="dark"
              size="large"
              class="detail-type-tag"
            >
              {{ selectedItem.type || selectedItem.label || '未知' }}
            </el-tag>
          </div>

          <!-- 名称/标签 -->
          <div class="detail-section" v-if="selectedItem.name">
            <div class="detail-section-title">名称</div>
            <div class="detail-name">{{ selectedItem.name }}</div>
          </div>

          <!-- 属性列表 -->
          <div class="detail-section">
            <div class="detail-section-title">属性</div>
            <div class="detail-props" v-if="detailProps.length">
              <div class="detail-prop-row" v-for="prop in detailProps" :key="prop.key">
                <span class="detail-prop-key">{{ prop.key }}</span>
                <span class="detail-prop-value" :title="prop.value">{{ prop.value }}</span>
              </div>
            </div>
            <el-empty v-else description="无属性" :image-size="40" />
          </div>

          <!-- 关系特有：端点信息 -->
          <template v-if="selectedItem.kind === 'edge'">
            <div class="detail-section">
              <div class="detail-section-title">起点</div>
              <div class="detail-endpoint">{{ selectedItem.sourceName || selectedItem.source }}</div>
            </div>
            <div class="detail-section">
              <div class="detail-section-title">终点</div>
              <div class="detail-endpoint">{{ selectedItem.targetName || selectedItem.target }}</div>
            </div>
          </template>

          <!-- 节点特有：路径检索（当前节点 → 目标节点，BFS 最短路） -->
          <template v-if="selectedItem.kind === 'node'">
            <div class="detail-section">
              <div class="detail-section-title">路径检索</div>
              <div class="path-form">
                <div class="path-row">
                  <span class="path-label">起点</span>
                  <span class="path-node" :title="selectedItem.name">{{ selectedItem.name }}</span>
                </div>
                <div class="path-row">
                  <span class="path-label">目标</span>
                  <el-select
                    v-model="pathTarget"
                    filterable
                    allow-create
                    default-first-option
                    placeholder="输入或选择目标节点"
                    size="small"
                    class="path-target"
                  >
                    <el-option
                      v-for="opt in pathOptions"
                      :key="opt.id"
                      :label="opt.label"
                      :value="opt.label"
                    />
                  </el-select>
                </div>
                <div class="path-actions">
                  <el-button size="small" type="primary" :loading="pathLoading" @click="findPath">
                    查询路径
                  </el-button>
                  <el-button v-if="pathResult" size="small" @click="clearPath">清除高亮</el-button>
                </div>
                <!-- 路径链回显 -->
                <div v-if="pathResult" class="path-chain">
                  <div class="path-chain-header">最短路径 · 共 {{ pathResult.hops }} 跳</div>
                  <div class="path-chain-body">
                    <template v-for="(hop, i) in pathResult.chain" :key="i">
                      <span class="chain-node" :style="{ color: hop.fromColor }">{{ hop.from }}</span>
                      <span class="chain-rel">
                        <span class="chain-rel-label">{{ hop.label }}</span>
                        <span class="chain-arrow">{{ hop.arrow }}</span>
                      </span>
                      <span
                        v-if="i === pathResult.chain.length - 1"
                        class="chain-node"
                        :style="{ color: hop.toColor }"
                      >{{ hop.to }}</span>
                    </template>
                    <span v-if="!pathResult.chain.length" class="chain-empty">起点即目标</span>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
        <div class="detail-empty" v-else>
          <el-empty description="点击节点或关系查看详情" :image-size="80" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, computed, nextTick, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Search, Refresh, FullScreen, Coin, Connection, Close, Clock } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import { projectApi, modelApi, exploreApi, ontologyApi } from '@/api'
import { G6Adapter } from '@/utils/graph/G6Adapter'
import { FG3DAdapter } from '@/utils/graph/FG3DAdapter'
import type { GraphAdapter, GraphEdge, GraphKind, GraphNode } from '@/utils/graph/types'

interface Project { id: string; projectName: string }
interface ModelInfo { id: string; modelName: string; projectId?: string }
interface Stats {
  nodeCount?: number
  relationCount?: number
  typeDistribution?: Record<string, number>
}

interface DetailItem {
  kind: 'node' | 'edge'
  id: string
  name?: string
  type?: string
  label?: string
  color?: string
  source?: string
  target?: string
  sourceName?: string
  targetName?: string
  rawData: Record<string, any>
}

const projects = ref<Project[]>([])
const allModels = ref<ModelInfo[]>([])
const modelId = ref<string | undefined>()
const keyword = ref('')
const stats = ref<Stats | null>(null)
const graphLoading = ref(false)
const selectedItem = ref<DetailItem | null>(null)
const graphKind = ref<GraphKind>('2d')

// 时间线
interface TimelineEvent {
  sourceId: string
  sourceName: string
  sourceType: string
  targetId: string
  targetName: string
  targetType: string
  relation: string
  time: string
  evidence: string
  relationId: string
}
const timelineLoading = ref(false)
const timeline = ref<TimelineEvent[]>([])
const activeTimelineIdx = ref<number>(-1)
// 右侧详情面板模式：node=节点/关系详情，timeline=时间线
const detailMode = ref<'node' | 'timeline'>('node')
// 底部时间轴：图谱时间节点列表 + 当前快照时间
const timeAxis = ref<string[]>([])
const snapshotTime = ref<string | null>(null)
// 节点时间快照：选中节点后仅展示该节点参与的时间线事件
const timelineFilterNodeId = ref<string | null>(null)
const timelineFilterNodeName = ref<string>('')
// 时间快照过滤：点击时间轴节点后，时间线仅展示该时刻及之前的事件（与图谱快照语义一致）
const timelineFilterTime = ref<string | null>(null)
const filteredTimeline = computed(() => {
  let list = timeline.value
  // 时间过滤：vt_from <= snapshotTime（字符串比较，与后端查询口径一致）
  if (timelineFilterTime.value) {
    const t = timelineFilterTime.value
    list = list.filter((ev) => ev.time && ev.time <= t)
  }
  // 节点过滤：仅展示该节点参与的事件
  if (timelineFilterNodeId.value) {
    const id = timelineFilterNodeId.value
    list = list.filter((ev) => ev.sourceId === id || ev.targetId === id)
  }
  return list
})

// 路径检索（BFS 最短路）
interface PathHop {
  from: string
  fromColor: string
  label: string
  arrow: string
  to: string
  toColor: string
}
const pathTarget = ref('')
const pathLoading = ref(false)
const pathResult = ref<{ hops: number; chain: PathHop[] } | null>(null)

const graphRef = ref<HTMLElement>()
const pieRef = ref<HTMLElement>()
let adapter: GraphAdapter | null = null
let pieChart: any = null
let resizeObserver: ResizeObserver | null = null
const nodeSet = new Map<string, GraphNode>()
const edgeSet = new Map<string, GraphEdge>()

// 本体实体类型颜色/图标映射（全局，覆盖所有本体）
const typeColorMap = new Map<string, string>()
const typeIconMap = new Map<string, string>()

const modelGrouped = computed(() => {
  const map: Record<string, ModelInfo[]> = {}
  allModels.value.forEach((m) => {
    const pid = String(m.projectId || 0)
    if (!map[pid]) map[pid] = []
    map[pid].push(m)
  })
  return Object.keys(map).map((pid) => {
    const project = projects.value.find((p) => String(p.id) === pid)
    return {
      projectId: pid,
      projectName: project?.projectName || '未知项目',
      models: map[pid]
    }
  })
})

const hasTypeDist = computed(() => {
  return stats.value?.typeDistribution && Object.keys(stats.value.typeDistribution).length > 0
})

const detailTitle = computed(() => {
  if (detailMode.value === 'timeline') return '时间线'
  if (!selectedItem.value) return '详情'
  return selectedItem.value.kind === 'node' ? '节点详情' : '关系详情'
})

const detailProps = computed(() => {
  if (!selectedItem.value) return []
  const raw = selectedItem.value.rawData || {}
  // 过滤掉系统字段和已在上方展示的字段（type/name 已在类型/名称区域展示）
  // createTime/updateTime 保留展示：ISO 格式可读，用于区分首次抽取与后续更新
  const excludeKeys = new Set([
    'elementId', 'labels', 'startNodeElementId', 'endNodeElementId',
    'relationType', 'modelId', 'type', 'name'
  ])
  return Object.entries(raw)
    .filter(([k]) => !excludeKeys.has(k))
    .map(([k, v]) => ({
      key: k,
      value: formatValue(v)
    }))
})

function formatValue(v: any): string {
  if (v === null || v === undefined) return '-'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

async function loadProjectsAndModels() {
  const pRes = await projectApi.list({ pageNum: 1, pageSize: 100 })
  projects.value = pRes.data?.records || pRes.data || []
  const mRes = await Promise.all(
    projects.value.map((p) => modelApi.list(p.id).then((r) => r.data?.records || r.data || []).catch(() => []))
  )
  allModels.value = mRes.flat().map((m: any) => ({
    id: m.id,
    modelName: m.modelName,
    projectId: m.projectId
  }))
}

async function onModelChange() {
  if (!modelId.value) return
  selectedItem.value = null
  pathResult.value = null
  pathTarget.value = ''
  keyword.value = ''
  timeline.value = []
  activeTimelineIdx.value = -1
  timelineFilterNodeId.value = null
  timelineFilterNodeName.value = ''
  timelineFilterTime.value = null
  snapshotTime.value = null
  timeAxis.value = []
  detailMode.value = 'node'
  adapter?.clearNodeHighlight()
  await loadStats()
  await loadInitialNodes()
  await loadTimeAxis()
}

async function loadStats() {
  if (!modelId.value) return
  const res = await exploreApi.stats(modelId.value)
  stats.value = res.data
  nextTick(() => renderPie())
}

function renderPie() {
  if (!pieRef.value || !hasTypeDist.value) return
  if (pieChart) pieChart.dispose()
  pieChart = echarts.init(pieRef.value)
  const dist = stats.value?.typeDistribution || {}
  const data = Object.entries(dist).map(([name, value]) => ({ name, value }))
  pieChart.setOption({
    tooltip: { trigger: 'item' },
    legend: { type: 'scroll', bottom: 0, textStyle: { fontSize: 11 } },
    series: [
      {
        name: '类型分布',
        type: 'pie',
        radius: ['40%', '70%'],
        center: ['50%', '45%'],
        label: { fontSize: 11 },
        data
      }
    ]
  })
}

async function loadInitialNodes(asOf?: string) {
  if (!modelId.value) return
  graphLoading.value = true
  try {
    const res = await exploreApi.nodes(modelId.value, 100, asOf)
    const data = res.data || {}
    const nodes = data.nodes || []
    const edges = data.edges || data.relations || []
    nodeSet.clear()
    edgeSet.clear()
    ensureAdapter()
    nodes.forEach((n: any) => {
      const id = String(n.elementId ?? n.id)
      nodeSet.set(id, transformNode(n))
    })
    edges.forEach((e: any) => {
      const key = `${e.source}-${e.target}-${e.label || ''}`
      edgeSet.set(key, transformEdge(e, key))
    })
    refreshGraph()
  } finally {
    graphLoading.value = false
  }
}

function transformNode(n: any): GraphNode {
  const id = String(n.elementId ?? n.id)
  const type = n.type || n.group || 'default'
  const color = getColorByType(type)
  return {
    id,
    label: n.name || n.label || n.id,
    group: type,
    color,
    style: { fill: color },
    dataType: type,
    rawData: n
  }
}

function transformEdge(e: any, key?: string): GraphEdge {
  const source = String(e.source)
  const target = String(e.target)
  const label = e.label || e.relation || ''
  return {
    id: key || `${source}-${target}-${label}-${Math.random().toString(36).slice(2, 6)}`,
    source,
    target,
    label,
    rawData: e
  }
}

const TYPE_COLORS = ['#409eff', '#67c23a', '#e6a23c', '#f56c6c', '#909399', '#9c27b0', '#00bcd4', '#ff9800', '#795548', '#607d8b']
function getColorByType(type?: string) {
  if (!type) return '#409eff'
  // 优先使用本体配置的颜色
  const ontologyColor = typeColorMap.get(type)
  if (ontologyColor) return ontologyColor
  let hash = 0
  for (let i = 0; i < type.length; i++) hash = type.charCodeAt(i) + ((hash << 5) - hash)
  return TYPE_COLORS[Math.abs(hash) % TYPE_COLORS.length]
}

/**
 * 加载所有本体的实体类型配置，构建 type -> color/icon 全局映射。
 * 图谱探索时节点颜色/图标优先使用本体配置，保证与本体管理一致。
 */
async function loadOntologyTypeConfig() {
  try {
    const res: any = await ontologyApi.list()
    const ontologies = res.data || []
    for (const ont of ontologies) {
      try {
        const etRes: any = await ontologyApi.entityTypes(ont.id)
        const ets = etRes.data || []
        for (const et of ets) {
          if (et.entityName) {
            if (et.color) typeColorMap.set(et.entityName, et.color)
            if (et.icon) typeIconMap.set(et.entityName, et.icon)
          }
        }
      } catch {
        // 单个本体加载失败不影响其他
      }
    }
    // 刷新已有节点颜色
    refreshNodeColors()
  } catch {
    // 忽略
  }
}

function refreshNodeColors() {
  let changed = false
  nodeSet.forEach((n) => {
    const type = n.dataType || n.group
    const color = getColorByType(type)
    if (n.color !== color) {
      n.color = color
      n.style = { ...n.style, fill: color }
      changed = true
    }
  })
  if (changed) refreshGraph()
}

function ensureAdapter() {
  if (adapter && adapter.kind === graphKind.value && graphRef.value) return
  // 销毁旧实例
  if (adapter) {
    adapter.destroy()
    adapter = null
  }
  if (!graphRef.value) return
  const handlers = {
    onNodeClick: (node: GraphNode) => selectNodeFromModel(node),
    onNodeDblClick: (node: GraphNode) => expandNeighbors(node.id),
    onEdgeClick: (edge: GraphEdge) => selectEdgeFromModel(edge),
    onCanvasClick: () => clearSelection()
  }
  adapter =
    graphKind.value === '2d'
      ? new G6Adapter({ handlers })
      : new FG3DAdapter({ handlers })
  adapter.mount(graphRef.value)
}

function onGraphKindChange() {
  if (!modelId.value) return
  // 切换模式：重建 adapter，用当前数据重绘
  ensureAdapter()
  refreshGraph()
  if (selectedItem.value && adapter) {
    if (selectedItem.value.kind === 'node') adapter.selectNode(selectedItem.value.id)
    else adapter.selectEdge(selectedItem.value.id)
  }
}

function selectNodeFromModel(model: GraphNode) {
  if (!adapter) return
  adapter.selectNode(model.id)
  const raw = model.rawData || {}
  selectedItem.value = {
    kind: 'node',
    id: model.id,
    name: raw.name || model.label,
    type: raw.type || model.dataType || model.group,
    color: model.color || getColorByType(raw.type),
    rawData: raw
  }
  // 点击节点 → 切换到节点详情模式，替换时间线
  detailMode.value = 'node'
}

function selectEdgeFromModel(model: GraphEdge) {
  if (!adapter) return
  adapter.selectEdge(model.id)
  const raw = model.rawData || {}
  const edgeData = raw.data || raw
  // 查找端点节点名称
  const sourceNode = nodeSet.get(String(model.source))
  const targetNode = nodeSet.get(String(model.target))
  selectedItem.value = {
    kind: 'edge',
    id: model.id,
    type: raw.label || model.label || edgeData.type,
    label: model.label,
    source: model.source,
    target: model.target,
    sourceName: sourceNode?.label || model.source,
    targetName: targetNode?.label || model.target,
    color: '#67c23a',
    rawData: edgeData
  }
  // 点击关系 → 切换到节点详情模式，替换时间线
  detailMode.value = 'node'
}

function clearSelection() {
  adapter?.clearSelection()
  selectedItem.value = null
  pathResult.value = null
  timelineFilterNodeId.value = null
  timelineFilterNodeName.value = ''
  timelineFilterTime.value = null
  // 若当前在时间线模式，关闭时间线回到收起状态
  if (detailMode.value === 'timeline') {
    detailMode.value = 'node'
  }
}

// ==================== 路径检索（BFS 最短路） ====================

// 目标节点候选：画布全部节点（排除当前节点）
const pathOptions = computed(() => {
  const selfId = selectedItem.value?.kind === 'node' ? selectedItem.value.id : ''
  return Array.from(nodeSet.values())
    .filter((n) => n.id !== selfId)
    .map((n) => ({ id: n.id, label: n.label }))
})

/** 解析目标节点 id：画布精确匹配 → 后端搜索兜底（画布可能是子图） */
async function resolveTargetId(name: string): Promise<string | undefined> {
  const local = Array.from(nodeSet.values()).find((n) => n.label === name)
  if (local) return local.id
  if (!modelId.value) return undefined
  try {
    const res = await exploreApi.search(modelId.value, name)
    const nodes = res.data?.nodes || []
    if (nodes.length) return String(nodes[0].elementId ?? nodes[0].id)
  } catch {
    /* 搜索失败走未命中提示 */
  }
  return undefined
}

async function findPath() {
  const current = selectedItem.value
  if (!modelId.value || current?.kind !== 'node') return
  const target = (pathTarget.value || '').trim()
  if (!target) {
    ElMessage.warning('请输入或选择目标节点')
    return
  }
  if (target === (current.name || current.label)) {
    // 起点即目标：0 跳路径
    pathResult.value = { hops: 0, chain: [] }
    adapter?.highlightPath([current.id], [])
    return
  }
  const targetId = await resolveTargetId(target)
  if (!targetId) {
    ElMessage.warning('未找到目标节点')
    return
  }
  pathLoading.value = true
  try {
    const res = await exploreApi.path(modelId.value, current.id, targetId)
    const data = res.data || {}
    if (!data.found) {
      ElMessage.warning(data.reason || '两节点间不存在可达路径')
      return
    }
    // 合并路径节点/边进画布（画布可能是子图，路径可能经过未加载节点），再高亮
    const pathNodes: any[] = data.nodes || []
    const pathEdges: any[] = data.edges || []
    const nodeIds: string[] = []
    pathNodes.forEach((n) => {
      const id = String(n.elementId ?? n.id)
      nodeIds.push(id)
      if (!nodeSet.has(id)) nodeSet.set(id, transformNode(n))
    })
    const edgeIds: string[] = []
    pathEdges.forEach((e) => {
      const key = `${e.source}-${e.target}-${e.label || ''}`
      if (!edgeSet.has(key)) edgeSet.set(key, transformEdge(e, key))
      edgeIds.push(key)
    })
    refreshGraph()
    adapter?.highlightPath(nodeIds, edgeIds)
    pathResult.value = {
      hops: Number(data.hops ?? edgeIds.length),
      chain: buildChain(pathNodes, pathEdges)
    }
    // 等待力导向布局收敛后再自适应画布，避免动画期间 fitView 不准
    adapter?.fitViewAfterLayout(60)
  } finally {
    pathLoading.value = false
  }
}

/** 组装路径链回显项：按遍历顺序 A -[谓词]- B，箭头方向对齐边的存储方向 */
function buildChain(pathNodes: any[], pathEdges: any[]): PathHop[] {
  const chain: PathHop[] = []
  for (let i = 0; i < pathEdges.length; i++) {
    const a = pathNodes[i]
    const b = pathNodes[i + 1]
    const e = pathEdges[i]
    if (!a || !b) break
    const aId = String(a.elementId ?? a.id)
    chain.push({
      from: a.name || a.label || aId,
      fromColor: getColorByType(a.type || a.group),
      label: e.label || '关联',
      arrow: e.source === aId ? '→' : '←',
      to: b.name || b.label || String(b.elementId ?? b.id),
      toColor: getColorByType(b.type || b.group)
    })
  }
  return chain
}

function clearPath() {
  pathResult.value = null
  pathTarget.value = ''
  adapter?.clearPathHighlight()
}

function refreshGraph() {
  if (!adapter) return
  adapter.setData(Array.from(nodeSet.values()), Array.from(edgeSet.values()))
}

async function expandNeighbors(nodeId: string) {
  const res = await exploreApi.neighbors(nodeId, snapshotTime.value ?? undefined)
  const data = res.data || {}
  const nodes = data.nodes || []
  const edges = data.edges || data.relations || []
  let added = 0
  nodes.forEach((n: any) => {
    const id = String(n.elementId ?? n.id)
    if (!nodeSet.has(id)) {
      nodeSet.set(id, transformNode(n))
      added++
    }
  })
  edges.forEach((e: any) => {
    const key = `${e.source}-${e.target}-${e.label || ''}`
    if (!edgeSet.has(key)) {
      edgeSet.set(key, transformEdge(e, key))
    }
  })
  if (added > 0) {
    ElMessage.success(`展开 ${added} 个邻居节点`)
    refreshGraph()
  } else {
    ElMessage.info('无新增邻居节点')
  }
}

async function handleSearch() {
  if (!modelId.value || !keyword.value.trim()) {
    ElMessage.warning('请选择模型并输入关键词')
    return
  }
  graphLoading.value = true
  try {
    const res = await exploreApi.search(modelId.value, keyword.value.trim(), snapshotTime.value ?? undefined)
    const data = res.data || {}
    const nodes = data.nodes || []
    const edges = data.edges || data.relations || []
    if (!nodes.length) {
      ElMessage.info('未找到匹配节点')
      adapter?.clearNodeHighlight()
      return
    }
    // 不清空画布：将搜索结果中不在画布上的节点/边补充进来，再高亮匹配节点
    const matchedIds: string[] = []
    let added = 0
    nodes.forEach((n: any) => {
      const id = String(n.elementId ?? n.id)
      matchedIds.push(id)
      if (!nodeSet.has(id)) {
        nodeSet.set(id, transformNode(n))
        added++
      }
    })
    edges.forEach((e: any) => {
      const key = `${e.source}-${e.target}-${e.label || ''}`
      if (!edgeSet.has(key)) edgeSet.set(key, transformEdge(e, key))
    })
    if (added > 0) refreshGraph()
    // 高亮所有匹配节点（其余节点保持正常显示，不压暗）
    adapter?.highlightNodes(matchedIds)
    ElMessage.success(`找到 ${nodes.length} 个匹配节点，已高亮`)
  } finally {
    graphLoading.value = false
  }
}

/** 清空搜索关键词时清除搜索高亮 */
function onKeywordClear() {
  if (!keyword.value) {
    adapter?.clearNodeHighlight()
  }
}

/* ============ 时间线 ============ */
async function toggleTimeline() {
  // 若当前已是时间线模式，则关闭（回到节点详情或收起）
  if (detailMode.value === 'timeline') {
    detailMode.value = 'node'
    return
  }
  // 切换到时间线模式：在右侧详情面板展示时间线，替换节点详情
  detailMode.value = 'timeline'
  selectedItem.value = null
  // 仅清除节点过滤，保留时间轴联动的时间过滤
  timelineFilterNodeId.value = null
  timelineFilterNodeName.value = ''
  if (modelId.value && !timeline.value.length) {
    await loadTimeline()
  }
  // 面板展开后调整图谱画布尺寸
  nextTick(() => {
    if (adapter && graphRef.value) {
      adapter.resize(graphRef.value.offsetWidth, graphRef.value.offsetHeight)
    }
  })
}

async function loadTimeline() {
  if (!modelId.value) return
  timelineLoading.value = true
  try {
    const res = await exploreApi.timeline(modelId.value)
    const list = (res.data || []) as TimelineEvent[]
    timeline.value = list
  } finally {
    timelineLoading.value = false
  }
}

// 加载图谱时间节点（关系 vt_from 去重升序），用于底部时间轴
async function loadTimeAxis() {
  if (!modelId.value) {
    timeAxis.value = []
    return
  }
  try {
    const res = await exploreApi.times(modelId.value)
    timeAxis.value = (res.data || []) as string[]
  } catch {
    timeAxis.value = []
  }
}

// 点击时间轴上的某个时间点，加载该时刻的图谱快照，并同步过滤时间线
async function onTimePointClick(time: string) {
  snapshotTime.value = time
  timelineFilterTime.value = time
  selectedItem.value = null
  await loadInitialNodes(time)
}

function onTimelineClick(ev: TimelineEvent, idx: number) {
  activeTimelineIdx.value = idx
  // 联动高亮图谱中对应的主体与客体节点
  const ids = [ev.sourceId, ev.targetId].filter(Boolean).map(String)
  if (ids.length) {
    adapter?.highlightNodes(ids)
  }
}

// 清除时间线过滤（节点过滤 + 时间过滤），并恢复图谱全量
async function clearTimelineFilter() {
  const hadTimeFilter = !!timelineFilterTime.value
  timelineFilterNodeId.value = null
  timelineFilterNodeName.value = ''
  timelineFilterTime.value = null
  // 若清除的是时间过滤，同步恢复图谱全量
  if (hadTimeFilter) {
    snapshotTime.value = null
    await loadInitialNodes()
  }
}

async function reloadGraph() {
  selectedItem.value = null
  pathResult.value = null
  pathTarget.value = ''
  keyword.value = ''
  activeTimelineIdx.value = -1
  timelineFilterNodeId.value = null
  timelineFilterNodeName.value = ''
  timelineFilterTime.value = null
  snapshotTime.value = null
  detailMode.value = 'node'
  adapter?.clearNodeHighlight()
  await loadInitialNodes()
}

function fitView() {
  adapter?.fitView(20)
}

function handleResize() {
  if (adapter && graphRef.value) {
    adapter.resize(graphRef.value.offsetWidth, graphRef.value.offsetHeight)
  }
  if (pieChart) pieChart.resize()
}

// 右侧面板（节点详情/时间线）展开/收起时，等待 CSS 过渡结束后调整图谱画布尺寸
watch([selectedItem, detailMode], () => {
  if (!adapter || !graphRef.value) return
  // 过渡过程中持续同步几次，结束后最终修正
  const steps = [60, 140, 260]
  steps.forEach((delay) => {
    setTimeout(() => {
      if (adapter && graphRef.value) {
        adapter.resize(graphRef.value.offsetWidth, graphRef.value.offsetHeight)
      }
    }, delay)
  })
})

onMounted(async () => {
  await loadProjectsAndModels()
  loadOntologyTypeConfig()
  window.addEventListener('resize', handleResize)
  // 监听画布容器尺寸变化：时间线/详情面板收起、窗口缩放时自动同步 G6 画布尺寸，
  // 避免 CSS width 过渡结束后留下空白区域
  if (graphRef.value) {
    resizeObserver = new ResizeObserver(() => {
      if (adapter && graphRef.value) {
        adapter.resize(graphRef.value.offsetWidth, graphRef.value.offsetHeight)
      }
    })
    resizeObserver.observe(graphRef.value)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  resizeObserver?.disconnect()
  resizeObserver = null
  if (adapter) {
    adapter.destroy()
    adapter = null
  }
  if (pieChart) {
    pieChart.dispose()
    pieChart = null
  }
})
</script>

<style scoped>
.explore-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-page);
  overflow: hidden;
}

/* 顶部页面头 */
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  padding: 16px 20px 14px;
  background: var(--bg-card);
  border-bottom: 1px solid var(--border-2);
  flex-shrink: 0;
}

.page-head-left {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--text-1);
  letter-spacing: 0.3px;
  display: flex;
  align-items: center;
  gap: 10px;
}

.page-title::before {
  content: '';
  width: 4px;
  height: 20px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-primary) 0%, var(--brand-accent) 100%);
}

.page-subtitle {
  font-size: 13px;
  color: var(--text-3);
  font-weight: 400;
  padding-left: 14px;
}

/* 三栏主体 */
.explore-body {
  flex: 1;
  display: flex;
  gap: 12px;
  padding: 12px;
  position: relative;
  overflow: hidden;
  min-height: 0;
}

/* 通用面板头 */
.panel-header {
  padding: 12px 16px;
  background: var(--bg-soft);
  border-bottom: 1px solid var(--border-2);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  border-radius: var(--r-lg) var(--r-lg) 0 0;
}

.panel-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-1);
  display: flex;
  align-items: center;
  gap: 8px;
}

.panel-title::before {
  content: '';
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-primary) 0%, var(--brand-accent) 100%);
}

.panel-actions {
  display: flex;
  gap: 8px;
}

/* 左侧控制面板 */
.explore-left {
  width: 288px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  z-index: 2;
}

.left-body {
  flex: 1;
  overflow: auto;
  padding: 16px;
}

.control-group {
  margin-bottom: 16px;
}

.control-label {
  display: block;
  font-size: 13px;
  color: var(--text-2);
  margin-bottom: 6px;
  font-weight: 500;
}

/* 分节分隔 */
.section-divider {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 18px 0 12px;
  color: var(--text-3);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.5px;
}

.section-divider::before {
  content: '';
  width: 3px;
  height: 12px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-primary), var(--brand-accent));
}

.section-divider-text {
  white-space: nowrap;
}

.section-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--border-2);
}

/* 统计 */
.stat-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 4px;
}

.stat-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  border-radius: var(--r-md);
  font-size: 13px;
  transition: all var(--t-fast);
}

.stat-item:hover {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
  transform: translateY(-1px);
}

.stat-icon {
  font-size: 16px;
  flex-shrink: 0;
}

.stat-icon--node {
  color: var(--brand-primary);
}

.stat-icon--edge {
  color: #67c23a;
}

.stat-label {
  flex: 1;
  color: var(--text-2);
}

.stat-value {
  font-weight: 700;
  color: var(--text-1);
  font-size: 16px;
}

.pie-chart {
  width: 100%;
  height: 220px;
  margin-top: 8px;
}

/* 提示 */
.tips {
  font-size: 12px;
  color: var(--text-3);
  line-height: 1.9;
  margin: 0;
  padding: 0;
  list-style: none;
}

.tips li {
  position: relative;
  padding-left: 14px;
}

.tips li::before {
  content: '';
  position: absolute;
  left: 2px;
  top: 10px;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--brand-primary);
  opacity: 0.55;
}

/* 中间图谱区域 */
.explore-center {
  flex: 1;
  display: flex;
  flex-direction: column;
  position: relative;
  min-width: 0;
  overflow: hidden;
}

.graph-wrap {
  flex: 1;
  display: flex;
  flex-direction: column;
  position: relative;
  background:
    radial-gradient(circle at 28% 22%, rgba(22, 93, 255, 0.05) 0%, transparent 42%),
    radial-gradient(circle at 78% 78%, rgba(99, 102, 241, 0.05) 0%, transparent 42%),
    var(--bg-soft);
  overflow: hidden;
  min-height: 0;
}

.graph-row {
  flex: 1;
  display: flex;
  flex-direction: row;
  min-height: 0;
  overflow: hidden;
}

.graph-main {
  flex: 1;
  position: relative;
  min-width: 0;
  overflow: hidden;
}

.graph-canvas {
  width: 100%;
  height: 100%;
}

/* 时间线面板 */
.timeline-panel {
  width: 340px;
  flex-shrink: 0;
  background: var(--bg-card);
  border-left: 1px solid var(--border-2);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: width var(--t-base), opacity var(--t-base);
}

.timeline-panel.timeline-collapsed {
  width: 0;
  border-left: none;
  opacity: 0;
  pointer-events: none;
}

.timeline-header {
  padding: 12px 16px;
  background: var(--bg-soft);
  border-bottom: 1px solid var(--border-2);
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.timeline-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-1);
}

.timeline-count {
  font-size: 12px;
  color: var(--text-3);
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  padding: 1px 8px;
  border-radius: 10px;
}

.timeline-header .el-button {
  margin-left: auto;
}

.timeline-filter {
  padding: 8px 16px;
  background: rgba(22, 93, 255, 0.06);
  border-bottom: 1px solid var(--border-2);
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  font-size: 12px;
}

.timeline-filter-label {
  color: var(--text-3);
}

.timeline-filter-node {
  color: var(--brand-primary);
  font-weight: 600;
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.timeline-filter .el-button {
  margin-left: auto;
}

.timeline-body {
  flex: 1;
  overflow-y: auto;
  padding: 12px 8px 12px 4px;
  min-height: 0;
}

.timeline-list {
  position: relative;
  padding-left: 8px;
}

.timeline-list::before {
  content: '';
  position: absolute;
  left: 19px;
  top: 6px;
  bottom: 6px;
  width: 2px;
  background: linear-gradient(180deg, var(--brand-primary), var(--brand-accent));
  opacity: 0.4;
  border-radius: 2px;
}

.timeline-item {
  position: relative;
  display: flex;
  gap: 12px;
  padding: 10px 8px 10px 2px;
  border-radius: 8px;
  cursor: pointer;
  transition: background var(--t-base);
}

.timeline-item:hover {
  background: var(--bg-hover, rgba(22, 93, 255, 0.06));
}

.timeline-item.active {
  background: rgba(22, 93, 255, 0.1);
}

.timeline-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  margin-top: 5px;
  flex-shrink: 0;
  border: 2px solid #fff;
  box-shadow: 0 0 0 2px var(--brand-primary);
  z-index: 1;
}

.timeline-content {
  flex: 1;
  min-width: 0;
}

.timeline-time {
  font-size: 12px;
  font-weight: 600;
  color: var(--brand-primary);
  margin-bottom: 4px;
  font-family: 'SF Mono', 'Consolas', monospace;
}

.timeline-event {
  font-size: 13px;
  color: var(--text-2);
  line-height: 1.5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.ev-node {
  font-weight: 600;
}

.ev-relation {
  color: var(--text-3);
  font-size: 12px;
  padding: 0 4px;
}

.timeline-evidence {
  font-size: 11px;
  color: var(--text-3);
  margin-top: 4px;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.graph-empty {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}

/* 底部时间轴 */
.time-axis {
  flex-shrink: 0;
  background: var(--bg-card);
  border-top: 1px solid var(--border-2);
  padding: 8px 16px 12px;
}

.time-axis-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.time-axis-title {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
}

.time-axis-title .el-icon {
  color: var(--brand-primary);
  font-size: 15px;
}

.time-axis-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.time-axis-count {
  font-size: 12px;
  color: var(--text-3);
}

.time-axis-track {
  position: relative;
  overflow-x: auto;
  overflow-y: hidden;
  min-height: 52px;
}

.time-axis-inner {
  position: relative;
  display: inline-flex;
  align-items: flex-start;
  gap: 0;
  padding: 18px 4px 4px;
  min-width: 100%;
  box-sizing: border-box;
}

.time-axis-line {
  position: absolute;
  left: 0;
  right: 0;
  top: 24px;
  height: 2px;
  background: linear-gradient(90deg, var(--brand-primary), var(--brand-accent));
  opacity: 0.35;
  border-radius: 2px;
}

.time-axis-node {
  position: relative;
  flex: 1 0 auto;
  min-width: 48px;
  display: flex;
  flex-direction: column;
  align-items: center;
  cursor: pointer;
  z-index: 1;
  transition: transform var(--t-base);
}

.time-axis-node:hover {
  transform: translateY(-2px);
}

.time-axis-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: var(--bg-card);
  border: 2px solid var(--brand-primary);
  box-shadow: 0 0 0 2px var(--bg-card);
  transition: all var(--t-base);
}

.time-axis-node:hover .time-axis-dot {
  background: var(--brand-primary);
  transform: scale(1.2);
}

.time-axis-node.active .time-axis-dot {
  background: var(--brand-primary);
  box-shadow: 0 0 0 3px rgba(22, 93, 255, 0.25);
  transform: scale(1.25);
}

.time-axis-label {
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-3);
  white-space: nowrap;
  font-family: 'SF Mono', 'Consolas', monospace;
  transition: color var(--t-base);
}

.time-axis-node:hover .time-axis-label,
.time-axis-node.active .time-axis-label {
  color: var(--brand-primary);
  font-weight: 600;
}

/* 右侧详情面板 —— flex 布局参与流，展开时挤压中间图谱 */
.explore-detail {
  width: 340px;
  max-width: 40%;
  flex-shrink: 0;
  background: var(--bg-card);
  border: 1px solid var(--border-2);
  border-radius: var(--r-lg);
  box-shadow: var(--shadow-2);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: width var(--t-base), opacity var(--t-base);
}

.explore-detail.detail-collapsed {
  width: 0;
  border: none;
  box-shadow: none;
  opacity: 0;
  pointer-events: none;
}

.detail-header {
  padding: 14px 16px;
  background: var(--bg-soft);
  border-bottom: 1px solid var(--border-2);
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-shrink: 0;
}

.detail-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-1);
  display: flex;
  align-items: center;
  gap: 8px;
}

.detail-title::before {
  content: '';
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-primary), var(--brand-accent));
}

.detail-body {
  flex: 1;
  overflow: auto;
  padding: 16px;
}

.detail-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.detail-section {
  margin-bottom: 18px;
}

.detail-section-title {
  font-size: 11px;
  color: var(--text-3);
  text-transform: uppercase;
  letter-spacing: 0.6px;
  margin-bottom: 8px;
  font-weight: 600;
}

.detail-type-tag {
  border: none !important;
  font-size: 13px !important;
  font-weight: 600 !important;
  padding: 5px 14px !important;
  height: auto !important;
  line-height: 1.5 !important;
  border-radius: var(--r-sm) !important;
}

.detail-name {
  font-size: 17px;
  font-weight: 700;
  color: var(--text-1);
  word-break: break-all;
  line-height: 1.4;
}

.detail-props {
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  border-radius: var(--r-md);
  overflow: hidden;
}

.detail-prop-row {
  display: flex;
  padding: 9px 12px;
  border-bottom: 1px solid var(--border-2);
  font-size: 13px;
  align-items: flex-start;
  gap: 12px;
  transition: background var(--t-fast);
}

.detail-prop-row:hover {
  background: var(--brand-primary-soft);
}

.detail-prop-row:last-child {
  border-bottom: none;
}

.detail-prop-key {
  color: var(--text-3);
  min-width: 88px;
  flex-shrink: 0;
  font-weight: 500;
  font-size: 12px;
}

.detail-prop-value {
  color: var(--text-1);
  word-break: break-all;
  flex: 1;
  font-weight: 500;
}

.detail-endpoint {
  font-size: 13px;
  color: var(--text-1);
  font-weight: 500;
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  padding: 8px 12px;
  border-radius: var(--r-md);
  word-break: break-all;
}

/* 路径检索 */
.path-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.path-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.path-label {
  color: var(--text-3);
  font-size: 12px;
  font-weight: 500;
  flex-shrink: 0;
  width: 28px;
}

.path-node {
  color: var(--text-1);
  font-weight: 600;
  word-break: break-all;
}

.path-target {
  flex: 1;
}

.path-actions {
  display: flex;
  gap: 8px;
}

.path-chain {
  margin-top: 4px;
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  border-radius: var(--r-md);
  padding: 10px 12px;
}

.path-chain-header {
  font-size: 12px;
  color: var(--text-3);
  font-weight: 600;
  margin-bottom: 8px;
}

.path-chain-body {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  font-size: 13px;
  line-height: 1.8;
}

.chain-node {
  font-weight: 600;
  word-break: break-all;
}

.chain-rel {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-3);
}

.chain-rel-label {
  font-size: 11px;
  background: var(--brand-primary-soft);
  border-radius: var(--r-sm);
  padding: 1px 6px;
  color: var(--text-2);
}

.chain-arrow {
  color: #e6a23c;
  font-weight: 700;
}

.chain-empty {
  color: var(--text-3);
  font-size: 13px;
}
</style>
