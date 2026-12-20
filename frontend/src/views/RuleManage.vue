<template>
  <div class="page-container">
    <div class="kg-card">
      <!-- 工具栏 -->
      <div class="toolbar">
        <div class="toolbar-left">
          <span class="tool-label">图谱模型</span>
          <el-select
            v-model="modelId"
            placeholder="选择图谱模型"
            style="width: 260px"
            filterable
            @change="loadList"
          >
            <el-option
              v-for="m in models"
              :key="m.id"
              :label="m.modelName"
              :value="m.id"
            />
          </el-select>
        </div>
        <div class="toolbar-right">
          <el-button :icon="Refresh" circle @click="loadList" />
          <el-button type="primary" :disabled="!modelId" @click="openAdd">
            新建规则
          </el-button>
        </div>
      </div>

      <!-- 规则列表 -->
      <div class="table-wrap">
        <el-table v-loading="loading" :data="list" style="width: 100%">
          <el-table-column prop="name" label="规则名称" min-width="160" />
          <el-table-column prop="description" label="描述" min-width="220" show-overflow-tooltip />
          <el-table-column prop="priority" label="优先级" width="90" align="center" />
          <el-table-column label="启用" width="90" align="center">
            <template #default="{ row }">
              <el-switch
                v-model="row.enabled"
                :active-value="1"
                :inactive-value="0"
                @change="toggleEnabled(row)"
              />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" align="center" fixed="right">
            <template #default="{ row }">
              <el-button size="small" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" type="danger" @click="handleDelete(row)">删除</el-button>
            </template>
          </el-table-column>

          <template #empty>
            <div class="empty-state">
              <el-icon :size="40" color="#c9cdd4"><SetUp /></el-icon>
              <p class="empty-title">还没有规则</p>
              <p class="empty-desc">选择图谱模型后点「新建规则」，用条件链描述战法判定逻辑</p>
            </div>
          </template>
        </el-table>
      </div>
    </div>

    <!-- 规则构造器 -->
    <el-dialog
      v-model="dialogVisible"
      class="rule-editor-dialog"
      :title="editingId ? '编辑规则' : '新建规则'"
      width="1060px"
      top="4vh"
      :close-on-click-modal="false"
      append-to-body
    >
      <div class="editor-grid">
        <!-- 左：构造区 -->
        <div class="editor-main">
          <!-- 基本信息 -->
          <section>
            <div class="name-row">
              <el-input
                v-model="name"
                class="name-input"
                placeholder="给这条规则起个名字，如「外部威胁目标拦截」"
                maxlength="100"
              />
              <div class="priority-box">
                <span class="mini-label">优先级</span>
                <el-input-number
                  v-model="priority"
                  :min="0"
                  :max="999"
                  :controls="false"
                  class="priority-input"
                />
              </div>
            </div>
            <el-input
              v-model="description"
              type="textarea"
              :rows="2"
              maxlength="500"
              placeholder="一句话说明这条规则在什么场景下使用（选填）"
            />
            <p class="field-hint">优先级数字越大越先参与推理</p>
          </section>

          <!-- 触发条件 -->
          <section class="sec">
            <div class="sec-head">
              <span class="sec-title">触发条件</span>
              <span class="sec-hint">全部满足才会命中</span>
              <span class="sec-count">{{ conditions.length }} 条</span>
            </div>

            <div class="chain">
              <div v-for="(c, i) in conditions" :key="c.uid" class="chain-item">
                <div class="chain-row">
                  <div class="rail">
                    <span class="idx">{{ String(i + 1).padStart(2, '0') }}</span>
                    <span v-if="i < conditions.length - 1" class="rail-line" />
                  </div>

                  <div class="cond-body" :class="{ 'is-error': conditionHasError(c, i) }">
                    <div class="cond-top">
                      <div class="kind-tabs" role="tablist">
                        <button
                          v-for="k in KINDS"
                          :key="k.value"
                          type="button"
                          role="tab"
                          class="kind-tab"
                          :class="{ active: c.kind === k.value }"
                          :aria-selected="c.kind === k.value"
                          @click="changeKind(c, k.value)"
                        >
                          {{ k.label }}
                        </button>
                      </div>
                      <button
                        type="button"
                        class="row-del"
                        title="删除这条条件"
                        @click="removeCondition(i)"
                      >
                        <el-icon><Delete /></el-icon>
                      </button>
                    </div>

                    <!-- 实体类型 -->
                    <div v-if="c.kind === 'entity_type'" class="fields">
                      <div class="f">
                        <span class="f-label">实体类型</span>
                        <el-select
                          v-model="c.entityType"
                          class="w-type"
                          placeholder="选择实体类型"
                          filterable
                          allow-create
                          default-first-option
                        >
                          <el-option
                            v-for="e in entityTypes"
                            :key="e.id"
                            :label="e.entityName"
                            :value="e.entityName"
                          />
                        </el-select>
                      </div>
                      <span
                        class="entity-alias"
                        :class="{ 'is-pending': !c.entityType }"
                        :title="c.entityType ? '后续条件用这个名称引用该实体' : '选择类型后自动命名'"
                      >
                        {{ c.entityType ? varLabel(c.varName) : '待命名' }}
                      </span>
                    </div>

                    <!-- 属性 -->
                    <div v-else-if="c.kind === 'property'" class="fields">
                      <template v-if="varList.length === 1">
                        <span class="f-label">作用于</span>
                        <span class="entity-ref">{{ varLabel(varList[0].value) }}</span>
                      </template>
                      <div v-else class="f">
                        <span class="f-label">实体</span>
                        <el-select
                          :model-value="c.varName"
                          class="w-var"
                          placeholder="选择或新建实体"
                          @change="(v: string) => onEntityPick(c, 'varName', v)"
                        >
                          <el-option-group v-if="varList.length" label="已有实体">
                            <el-option
                              v-for="v in varList"
                              :key="v.value"
                              :label="v.label"
                              :value="v.value"
                            />
                          </el-option-group>
                          <el-option-group label="新建指定类型实体">
                            <el-option
                              v-for="e in entityTypes"
                              :key="'new-' + e.id"
                              :label="`＋ ${e.entityName}`"
                              :value="`${NEW_TYPED_PREFIX}${e.entityName}`"
                            />
                          </el-option-group>
                          <el-option label="＋ 不限类型实体" :value="NEW_UNTYPED" />
                        </el-select>
                      </div>
                      <div class="f">
                        <span class="f-label">属性</span>
                        <el-select
                          v-model="c.attr"
                          class="w-attr"
                          placeholder="属性名"
                          filterable
                          allow-create
                          default-first-option
                          @visible-change="(open: boolean) => open && loadProps(c)"
                        >
                          <el-option
                            v-for="p in propsOf(c)"
                            :key="p.propertyName"
                            :label="p.propertyName"
                            :value="p.propertyName"
                          />
                        </el-select>
                      </div>
                      <div class="f">
                        <el-select v-model="c.op" class="w-op">
                          <el-option v-for="o in OPS" :key="o.value" :label="o.label" :value="o.value" />
                        </el-select>
                      </div>
                      <div class="f">
                        <el-input v-model="c.value" class="w-value" placeholder="值" />
                      </div>
                    </div>

                    <!-- 关系 -->
                    <div v-else-if="c.kind === 'relation'" class="fields">
                      <div class="f">
                        <span class="f-label">头实体</span>
                        <el-select
                          :model-value="c.head"
                          class="w-var"
                          placeholder="选择或新建头实体"
                          @change="(v: string) => onEntityPick(c, 'head', v)"
                        >
                          <el-option-group v-if="varList.length" label="已有实体">
                            <el-option
                              v-for="v in varList"
                              :key="v.value"
                              :label="v.label"
                              :value="v.value"
                            />
                          </el-option-group>
                          <el-option-group label="新建指定类型实体">
                            <el-option
                              v-for="e in entityTypes"
                              :key="'new-' + e.id"
                              :label="`＋ ${e.entityName}`"
                              :value="`${NEW_TYPED_PREFIX}${e.entityName}`"
                            />
                          </el-option-group>
                          <el-option label="＋ 不限类型实体" :value="NEW_UNTYPED" />
                        </el-select>
                      </div>
                      <div class="f">
                        <el-select
                          v-model="c.predicate"
                          class="w-pred"
                          placeholder="关系（如 威胁）"
                          filterable
                          allow-create
                          default-first-option
                        >
                          <el-option
                            v-for="r in relationTypeNames"
                            :key="r"
                            :label="r"
                            :value="r"
                          />
                        </el-select>
                      </div>
                      <div class="f">
                        <span class="f-label">→ 尾实体</span>
                        <el-select
                          :model-value="c.tail"
                          class="w-var"
                          placeholder="选择或新建尾实体"
                          @change="(v: string) => onEntityPick(c, 'tail', v)"
                        >
                          <el-option-group v-if="varList.length" label="已有实体">
                            <el-option
                              v-for="v in varList"
                              :key="v.value"
                              :label="v.label"
                              :value="v.value"
                            />
                          </el-option-group>
                          <el-option-group label="新建指定类型实体">
                            <el-option
                              v-for="e in entityTypes"
                              :key="'new-' + e.id"
                              :label="`＋ ${e.entityName}`"
                              :value="`${NEW_TYPED_PREFIX}${e.entityName}`"
                            />
                          </el-option-group>
                          <el-option label="＋ 不限类型实体" :value="NEW_UNTYPED" />
                        </el-select>
                      </div>
                    </div>

                    <!-- 时间 -->
                    <div v-else class="fields">
                      <div class="f">
                        <span class="f-label">时点</span>
                        <el-date-picker
                          v-model="c.asOf"
                          type="date"
                          value-format="YYYY-MM-DD"
                          placeholder="某天"
                          class="w-date"
                        />
                      </div>
                      <span class="f-label">或区间</span>
                      <div class="f">
                        <el-date-picker
                          v-model="c.fromTime"
                          type="date"
                          value-format="YYYY-MM-DD"
                          placeholder="起"
                          class="w-date"
                        />
                        <span class="f-label">至</span>
                        <el-date-picker
                          v-model="c.toTime"
                          type="date"
                          value-format="YYYY-MM-DD"
                          placeholder="止"
                          class="w-date"
                        />
                      </div>
                      <span class="f-note">作用于上一条关系</span>
                    </div>
                  </div>
                </div>

                <div v-if="i < conditions.length - 1" class="and-row">
                  <span class="and-pill">且</span>
                </div>
              </div>
            </div>

            <button type="button" class="add-line" @click="addCondition()">
              <el-icon><Plus /></el-icon>
              添加条件
            </button>
          </section>

          <!-- 执行动作 -->
          <section class="sec">
            <div class="sec-head">
              <span class="sec-title">执行动作</span>
              <span class="sec-hint">命中后产出什么</span>
              <span class="sec-count">{{ actions.length }} 条</span>
            </div>

            <div class="chain">
              <div v-for="(a, i) in actions" :key="a.uid" class="chain-item">
                <div class="chain-row">
                  <div class="rail">
                    <span class="idx">{{ String(i + 1).padStart(2, '0') }}</span>
                    <span v-if="i < actions.length - 1" class="rail-line" />
                  </div>

                  <div class="cond-body" :class="{ 'is-error': actionHasError(a, i) }">
                    <div class="cond-top">
                      <div class="kind-tabs" role="tablist">
                        <button
                          type="button"
                          role="tab"
                          class="kind-tab"
                          :class="{ active: a.kind === 'recommend' }"
                          :aria-selected="a.kind === 'recommend'"
                          @click="a.kind = 'recommend'"
                        >
                          即时建议
                        </button>
                        <button
                          type="button"
                          role="tab"
                          class="kind-tab"
                          :class="{ active: a.kind === 'derive_relation' }"
                          :aria-selected="a.kind === 'derive_relation'"
                          @click="a.kind = 'derive_relation'"
                        >
                          推导关系
                        </button>
                      </div>
                      <button
                        type="button"
                        class="row-del"
                        title="删除这条动作"
                        @click="removeAction(i)"
                      >
                        <el-icon><Delete /></el-icon>
                      </button>
                    </div>

                    <template v-if="a.kind === 'recommend'">
                      <el-input
                        v-model="a.content"
                        type="textarea"
                        :rows="2"
                        placeholder="命中后给出的建议，如：对「作战平台」执行前出拦截"
                      />
                      <div class="var-insert">
                        <span class="f-label">插入实体</span>
                        <button
                          v-for="v in varList"
                          :key="v.value"
                          type="button"
                          class="var-chip"
                          :title="`插入 ${v.value}`"
                          @click="insertVar(a, v.value)"
                        >
                          {{ v.label }}
                        </button>
                        <span v-if="!varList.length" class="f-note">先在条件里定义实体</span>
                      </div>
                      <p class="field-hint">推导关系会先弹确认，通过后才写入图谱</p>
                    </template>

                    <template v-else>
                      <div class="fields">
                        <div class="f">
                          <span class="f-label">头实体</span>
                          <el-select
                            :model-value="a.head"
                            class="w-var"
                            placeholder="头实体"
                            @change="(v: string) => onVarChange(a, 'head', v)"
                          >
                            <el-option
                              v-for="v in varList"
                              :key="v.value"
                              :label="v.label"
                              :value="v.value"
                            />
                          </el-select>
                        </div>
                        <div class="f">
                          <span class="f-label">推导出</span>
                          <el-input v-model="a.predicate" class="w-pred" placeholder="关系名，如 需反制" />
                        </div>
                        <div class="f">
                          <span class="f-label">→ 尾实体</span>
                          <el-select
                            :model-value="a.tail"
                            class="w-var"
                            placeholder="尾实体"
                            @change="(v: string) => onVarChange(a, 'tail', v)"
                          >
                            <el-option
                              v-for="v in varList"
                              :key="v.value"
                              :label="v.label"
                              :value="v.value"
                            />
                          </el-select>
                        </div>
                        <div class="f">
                          <span class="f-label">置信度</span>
                          <el-input-number
                            v-model="a.confidence"
                            :min="0"
                            :max="1"
                            :step="0.05"
                            :controls="false"
                            class="w-conf"
                          />
                        </div>
                      </div>
                      <p class="field-hint">推导关系会先弹确认，通过后才写入图谱</p>
                    </template>
                  </div>
                </div>

                <div v-if="i < actions.length - 1" class="and-row">
                  <span class="and-pill">并且</span>
                </div>
              </div>
            </div>

            <button type="button" class="add-line" @click="addAction()">
              <el-icon><Plus /></el-icon>
              添加动作
            </button>
          </section>
        </div>

        <!-- 右：预览 -->
        <aside class="editor-aside">
          <div class="aside-head">
            <span class="aside-title">规则预览</span>
            <span class="aside-stat">
              {{ conditions.length }} 条条件，{{ actions.length }} 个动作，{{ varList.length }} 个实体
            </span>
          </div>

          <div class="preview">
            <p class="preview-line">
              <span class="kw">当</span>
              <template v-if="!conditions.length">
                <span class="muted">（还没有条件）</span>
              </template>
              <template v-for="(c, i) in conditions" :key="c.uid">
                <span v-if="i" class="kw"> 且 </span>
                <span v-for="(p, pi) in condParts(c)" :key="pi" :class="p.k">
                  {{ p.t }}
                </span>
              </template>
              <span class="kw">，则</span>
            </p>
            <p class="preview-line">
              <template v-if="!actions.length">
                <span class="muted">（还没有动作）</span>
              </template>
              <template v-for="(a, i) in actions" :key="a.uid">
                <span v-if="i" class="kw">，并且 </span>
                <span v-for="(p, pi) in actionParts(a)" :key="pi" :class="p.k">
                  {{ p.t }}
                </span>
              </template>
            </p>
          </div>

          <div class="check-block">
            <div class="aside-head">
              <span class="aside-title">检查</span>
              <span v-if="!problems.length" class="ok-dot">可以保存</span>
            </div>
            <ul v-if="problems.length" class="problem-list">
              <li v-for="(p, i) in problems" :key="i">{{ p }}</li>
            </ul>
            <p v-else class="muted">条件与动作都已完整</p>
          </div>

          <div class="json-block">
            <button type="button" class="json-toggle" @click="showJson = !showJson">
              {{ showJson ? '收起' : '查看' }}将要提交的数据
              <span class="caret">{{ showJson ? '▴' : '▾' }}</span>
            </button>
            <pre v-if="showJson" class="code">{{ payloadPreview }}</pre>
          </div>
        </aside>
      </div>

      <template #footer>
        <div class="footer-bar">
          <span class="footer-hint">
            {{ problems.length ? `还有 ${problems.length} 项待完善` : '检查通过' }}
          </span>
          <div class="footer-actions">
            <el-button @click="dialogVisible = false">取消</el-button>
            <el-button type="primary" :loading="submitting" @click="handleSubmit">
              保存规则
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Delete, Plus, SetUp } from '@element-plus/icons-vue'
import {
  ruleApi,
  modelApi,
  entityTypeApi,
  type RuleConditionItem,
  type RuleActionItem
} from '@/api'

/* ============ 列表 ============ */

interface Rule {
  id: number
  modelId: number
  name: string
  description?: string
  priority: number
  enabled: number
}

const loading = ref(false)
const list = ref<Rule[]>([])
const models = ref<{ id: number; modelName: string }[]>([])
const modelId = ref<number | null>(null)

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const submitting = ref(false)

/* ============ 图谱 schema ============ */

interface EntityType { id: number | string; entityName: string }
interface RelationType { id: number | string; relationName: string; sourceEntityTypeId: number | string; targetEntityTypeId: number | string }
interface Property { id: number | string; propertyName: string }

const entityTypes = ref<EntityType[]>([])
const relationTypes = ref<RelationType[]>([])
const propsCache = ref<Record<string, Property[]>>({})

const relationTypeNames = computed(() => {
  const names: string[] = []
  relationTypes.value.forEach((r) => {
    if (r.relationName && !names.includes(r.relationName)) names.push(r.relationName)
  })
  return names
})

async function loadSchema() {
  if (!modelId.value) return
  try {
    const res = await modelApi.detail(modelId.value)
    const data = res.data || {}
    entityTypes.value = data.entityTypes || []
    relationTypes.value = data.relationTypes || []
    propsCache.value = {}
  } catch {
    // schema 拉取失败时退化为手填，不阻断编辑
  }
}

async function loadProps(c: CondForm) {
  const typeName = entityTypeOf(c.varName)
  if (!typeName || propsCache.value[typeName]) return
  const et = entityTypes.value.find((e) => e.entityName === typeName)
  if (!et) {
    propsCache.value[typeName] = []
    return
  }
  try {
    const res = await entityTypeApi.properties(et.id)
    propsCache.value[typeName] = res.data || []
  } catch {
    propsCache.value[typeName] = []
  }
}

function propsOf(c: CondForm): Property[] {
  return propsCache.value[entityTypeOf(c.varName)] || []
}

/* ============ 表单模型 ============ */

type Kind = 'entity_type' | 'property' | 'relation' | 'temporal'
type ActionKind = 'recommend' | 'derive_relation'

interface CondForm {
  uid: number
  kind: Kind
  raw: Record<string, any>
  varName: string
  entityType: string
  attr: string
  op: string
  value: string
  head: string
  predicate: string
  tail: string
  asOf: string
  fromTime: string
  toTime: string
}

interface ActForm {
  uid: number
  kind: ActionKind
  content: string
  head: string
  predicate: string
  tail: string
  confidence: number
}

const KINDS: { value: Kind; label: string }[] = [
  { value: 'entity_type', label: '实体类型' },
  { value: 'property', label: '属性' },
  { value: 'relation', label: '关系' },
  { value: 'temporal', label: '时间' }
]

const OPS = [
  { value: '=', label: '=' },
  { value: '!=', label: '≠' },
  { value: '>', label: '>' },
  { value: '>=', label: '≥' },
  { value: '<', label: '<' },
  { value: '<=', label: '≤' },
  { value: 'contains', label: '包含' }
]

const name = ref('')
const description = ref('')
const priority = ref(0)
const conditions = ref<CondForm[]>([])
const actions = ref<ActForm[]>([])
const showJson = ref(false)

let uidSeed = 0
const nextUid = () => ++uidSeed

/* ============ 变量 ============ */

const norm = (v: string) => (v ? (v.startsWith('?') ? v : '?' + v) : '')

/** 实体下拉里「新建」选项的占位值前缀 */
const NEW_TYPED_PREFIX = '__new_type__:'
const NEW_UNTYPED = '__new_untyped__'

/** 条件中声明的全部实体变量（按出现顺序） */
const varList = computed<{ value: string; label: string }[]>(() => {
  const order: string[] = []
  const push = (v: string) => {
    const n = norm(v)
    if (n && !order.includes(n)) order.push(n)
  }
  const typeOf: Record<string, string> = {}

  for (const c of conditions.value) {
    if (c.kind === 'entity_type') {
      push(c.varName)
      if (c.entityType) typeOf[norm(c.varName)] = c.entityType
    } else if (c.kind === 'property') {
      push(c.varName)
    } else if (c.kind === 'relation') {
      push(c.head)
      push(c.tail)
    }
  }

  const total: Record<string, number> = {}
  const bases = order.map((v) => typeOf[v] || '任意类型实体')
  bases.forEach((b) => (total[b] = (total[b] || 0) + 1))

  const seen: Record<string, number> = {}
  return order.map((v, i) => {
    const base = bases[i]
    if (total[base] > 1) {
      seen[base] = (seen[base] || 0) + 1
      return { value: v, label: `${base} ${String.fromCharCode(64 + seen[base])}` }
    }
    return { value: v, label: base }
  })
})

const varLabel = (v: string) => {
  const hit = varList.value.find((x) => x.value === norm(v))
  return hit ? hit.label : norm(v) || '未指定'
}

const entityTypeOf = (v: string) => {
  const n = norm(v)
  const c = conditions.value.find((x) => x.kind === 'entity_type' && norm(x.varName) === n)
  return c?.entityType || ''
}

function newVarName(): string {
  const used = new Set(varList.value.map((v) => v.value))
  for (let i = 0; i < 26; i++) {
    const candidate = '?' + String.fromCharCode(97 + i)
    if (!used.has(candidate)) return candidate
  }
  return '?v' + Date.now()
}

// 只有一个实体时，属性条件自动绑定到它，无需再选实体
watch(
  () => varList.value.map((v) => v.value),
  (vars) => {
    if (vars.length !== 1) return
    conditions.value.forEach((c) => {
      if (c.kind === 'property' && norm(c.varName) !== vars[0]) {
        c.varName = vars[0]
      }
    })
  }
)

function onVarChange(
  target: any,
  field: 'varName' | 'head' | 'tail',
  value: string
) {
  target[field] = value
}

/**
 * 条件里的实体选择：已有实体直接引用；
 * 新建指定类型实体时自动在条件链补一条实体类型条件并生成新变量；
 * 新建不限类型实体时直接生成无类型变量（引擎按任意类型匹配）。
 */
function onEntityPick(target: CondForm, field: 'varName' | 'head' | 'tail', value: string) {
  if (value === NEW_UNTYPED) {
    target[field] = newVarName()
    return
  }
  if (value.startsWith(NEW_TYPED_PREFIX)) {
    const entityType = value.slice(NEW_TYPED_PREFIX.length)
    const varName = newVarName()
    const cond: CondForm = { ...blankCond('entity_type'), varName, entityType }
    const idx = conditions.value.findIndex((x) => x.uid === target.uid)
    if (idx >= 0) {
      conditions.value.splice(idx, 0, cond)
    } else {
      conditions.value.push(cond)
    }
    target[field] = varName
    return
  }
  target[field] = value
}

/* ============ 条件增删 ============ */

function blankCond(kind: Kind = 'entity_type'): CondForm {
  return {
    uid: nextUid(),
    kind,
    raw: {},
    varName: '',
    entityType: '',
    attr: '',
    op: '=',
    value: '',
    head: '',
    predicate: '',
    tail: '',
    asOf: '',
    fromTime: '',
    toTime: ''
  }
}

function addCondition(kind: Kind = 'entity_type') {
  const c = blankCond(kind)
  if (kind === 'entity_type') c.varName = newVarName()
  if (kind === 'property') c.varName = varList.value[0]?.value || ''
  if (kind === 'relation') {
    c.head = varList.value[0]?.value || ''
    c.tail = varList.value[1]?.value || ''
  }
  conditions.value.push(c)
}

function removeCondition(i: number) {
  conditions.value.splice(i, 1)
}

function changeKind(c: CondForm, kind: Kind) {
  if (c.kind === kind) return
  c.kind = kind
  c.raw = {}
  if (kind === 'entity_type') {
    // 实体类型条件各自声明一个实体；若沿用的变量已被其他实体类型条件声明，则改用新变量
    const n = norm(c.varName)
    const declaredElsewhere = !!n && conditions.value.some(
      (x) => x.uid !== c.uid && x.kind === 'entity_type' && norm(x.varName) === n
    )
    if (!n || declaredElsewhere) c.varName = newVarName()
  } else if (kind === 'property') {
    if (!c.varName) c.varName = varList.value[0]?.value || ''
  } else if (kind === 'relation') {
    if (!c.head) c.head = varList.value[0]?.value || ''
    if (!c.tail) c.tail = varList.value[1]?.value || ''
  }
}

/* ============ 动作增删 ============ */

function addAction() {
  actions.value.push({
    uid: nextUid(),
    kind: 'recommend',
    content: '',
    head: varList.value[0]?.value || '',
    predicate: '',
    tail: varList.value[1]?.value || '',
    confidence: 0.9
  })
}

function removeAction(i: number) {
  actions.value.splice(i, 1)
}

function insertVar(a: ActForm, v: string) {
  a.content = (a.content ? a.content.trimEnd() + ' ' : '') + v
}

/* ============ 校验 ============ */

function conditionHasError(c: CondForm, i: number): boolean {
  return problems.value.some((p) => p.startsWith(`条件 ${i + 1}：`))
}

function actionHasError(a: ActForm, i: number): boolean {
  return problems.value.some((p) => p.startsWith(`动作 ${i + 1}：`))
}

const problems = computed<string[]>(() => {
  const out: string[] = []
  if (!name.value.trim()) out.push('规则名称还没填')
  if (!conditions.value.length) out.push('至少需要 1 个触发条件')
  if (!actions.value.length) out.push('至少需要 1 个执行动作')

  const declared = new Set(varList.value.map((v) => v.value))
  const firstRelationIdx = conditions.value.findIndex((c) => c.kind === 'relation')

  conditions.value.forEach((c, i) => {
    const n = i + 1
    if (c.kind === 'entity_type') {
      if (!c.entityType.trim()) out.push(`条件 ${n}：还没选择实体类型`)
    } else if (c.kind === 'property') {
      if (!c.varName) out.push(`条件 ${n}：还没指定作用实体`)
      if (!c.attr.trim()) out.push(`条件 ${n}：还没选择属性`)
      if (!String(c.value).trim()) out.push(`条件 ${n}：属性值还没填`)
    } else if (c.kind === 'relation') {
      if (!c.head) out.push(`条件 ${n}：关系起点还没选`)
      if (!c.predicate.trim()) out.push(`条件 ${n}：关系谓词还没填`)
      if (!c.tail) out.push(`条件 ${n}：关系终点还没选`)
      if (c.head && c.tail && c.head === c.tail) {
        out.push(`条件 ${n}：关系起点和终点不能是同一实体`)
      }
    } else if (c.kind === 'temporal') {
      if (!c.asOf && !c.fromTime && !c.toTime) out.push(`条件 ${n}：至少填一个时间`)
      if (firstRelationIdx === -1 || i < firstRelationIdx) {
        out.push(`条件 ${n}：时间条件要放在关系条件之后`)
      }
    }
  })

  actions.value.forEach((a, i) => {
    const n = i + 1
    if (a.kind === 'recommend') {
      if (!a.content.trim()) {
        out.push(`动作 ${n}：建议文案还没填`)
      } else {
        for (const m of a.content.matchAll(/\?[A-Za-z_]\w*/g)) {
          if (!declared.has(m[0])) {
            out.push(`动作 ${n}：引用了未定义的实体「${m[0]}」`)
          }
        }
      }
    } else {
      if (!a.head) out.push(`动作 ${n}：推导头实体还没选`)
      else if (!declared.has(norm(a.head))) out.push(`动作 ${n}：推导头实体引用了未定义的实体「${a.head}」`)
      if (!a.predicate.trim()) out.push(`动作 ${n}：推导谓词还没填`)
      if (!a.tail) out.push(`动作 ${n}：推导尾实体还没选`)
      else if (!declared.has(norm(a.tail))) out.push(`动作 ${n}：推导尾实体引用了未定义的实体「${a.tail}」`)
    }
  })

  return Array.from(new Set(out))
})

/* ============ 预览 ============ */

interface Part { t: string; k?: 'tok' | 'op' }

function condParts(c: CondForm): Part[] {
  if (c.kind === 'entity_type') {
    // 自然语言里明确写出实体类型；同类型多个实体用 A/B 区分
    if (!c.entityType) {
      return [
        { t: varLabel(c.varName), k: 'tok' },
        { t: ' 类型未选' }
      ]
    }
    const label = varLabel(c.varName)
    const suffix = label.startsWith(c.entityType) ? label.slice(c.entityType.length).trim() : ''
    return [
      { t: '存在 类型为 ', k: 'op' },
      { t: c.entityType, k: 'tok' },
      { t: ` 的实体${suffix ? ` ${suffix}` : ''}` }
    ]
  }
  if (c.kind === 'property') {
    return [
      { t: varLabel(c.varName), k: 'tok' },
      { t: ' 的 ' },
      { t: c.attr || '未选属性', k: 'tok' },
      { t: ` ${opLabel(c.op)} `, k: 'op' },
      { t: c.value || '?', k: 'tok' }
    ]
  }
  if (c.kind === 'relation') {
    return [
      { t: varLabel(c.head), k: 'tok' },
      { t: ` → ${c.predicate || '未填关系'} → `, k: 'op' },
      { t: varLabel(c.tail), k: 'tok' }
    ]
  }
  const time = c.asOf || [c.fromTime, c.toTime].filter(Boolean).join(' 至 ')
  return [
    { t: '在 ' },
    { t: time || '未填时间', k: 'tok' }
  ]
}

function actionParts(a: ActForm): Part[] {
  if (a.kind === 'recommend') {
    const text = a.content
      ? a.content.replace(/\?[A-Za-z_]\w*/g, (m) => varLabel(m))
      : '未填写建议'
    return [{ t: text }]
  }
  return [
    { t: varLabel(a.head), k: 'tok' },
    { t: ` → ${a.predicate || '未填关系'} → `, k: 'op' },
    { t: varLabel(a.tail), k: 'tok' }
  ]
}

function opLabel(op: string) {
  return OPS.find((o) => o.value === op)?.label || op
}

/* ============ 序列化 ============ */

function condParams(c: CondForm): Record<string, any> {
  let base: Record<string, any> = {}
  if (c.kind === 'entity_type') {
    base = { type: c.entityType }
  } else if (c.kind === 'property') {
    base = { attr: c.attr, op: c.op, value: c.value }
  } else if (c.kind === 'relation') {
    base = {
      head: c.head,
      predicate: c.predicate,
      tail: c.tail,
      direction: 'out'
    }
  } else {
    base = {}
    if (c.asOf) base.as_of = c.asOf
    if (c.fromTime) base.from_time = c.fromTime
    if (c.toTime) base.to_time = c.toTime
  }
  // 保留后端可能存在但表单未覆盖的字段（如 hops），避免编辑时丢数据
  return { ...c.raw, ...base }
}

function buildConditions(): RuleConditionItem[] {
  return conditions.value.map((c, i) => ({
    kind: c.kind,
    varName: c.kind === 'relation' ? '' : norm(c.varName),
    params: JSON.stringify(condParams(c)),
    sortOrder: i + 1
  }))
}

function buildActions(): RuleActionItem[] {
  return actions.value.map((a) =>
    a.kind === 'recommend'
      ? { kind: 'recommend', content: a.content, confidence: a.confidence }
      : {
          kind: 'derive_relation',
          head: a.head,
          predicate: a.predicate,
          tail: a.tail,
          confidence: a.confidence
        }
  )
}

const payloadPreview = computed(() =>
  JSON.stringify(
    {
      name: name.value || '（未命名）',
      description: description.value,
      priority: priority.value,
      conditions: conditions.value.map((c, i) => ({
        kind: c.kind,
        varName: c.kind === 'relation' ? '' : norm(c.varName),
        params: condParams(c),
        sortOrder: i + 1
      })),
      actions: actions.value.map((a) =>
        a.kind === 'recommend'
          ? { kind: 'recommend', content: a.content, confidence: a.confidence }
          : {
              kind: a.kind,
              head: a.head,
              predicate: a.predicate,
              tail: a.tail,
              confidence: a.confidence
            }
      )
    },
    null,
    2
  )
)

/* ============ 打开编辑 ============ */

function safeParseParams(p: unknown): Record<string, any> {
  if (!p) return {}
  if (typeof p === 'object') return p as Record<string, any>
  try {
    const v = JSON.parse(String(p))
    return v && typeof v === 'object' ? v : {}
  } catch {
    return {}
  }
}

function fromDetail(d: any): CondForm {
  const p = safeParseParams(d.params)
  const kind = (d.kind || 'entity_type') as Kind
  const rawHead = norm(p.head || '')
  const rawTail = norm(p.tail || '')
  // 历史数据里的「被指向」统一换成头尾互换，界面只表达 头实体 → 尾实体
  const reversed = p.direction === 'in'
  return {
    uid: nextUid(),
    kind,
    raw: p,
    varName: norm(d.varName || ''),
    entityType: String(p.type || ''),
    attr: String(p.attr || ''),
    op: String(p.op || '='),
    value: p.value === undefined || p.value === null ? '' : String(p.value),
    head: reversed ? rawTail : rawHead,
    predicate: String(p.predicate || ''),
    tail: reversed ? rawHead : rawTail,
    asOf: String(p.as_of || ''),
    fromTime: String(p.from_time || ''),
    toTime: String(p.to_time || '')
  }
}

async function loadModels() {
  try {
    const res = await modelApi.list()
    models.value = res.data?.records || res.data || []
    if (!modelId.value && models.value.length) {
      modelId.value = models.value[0].id
      loadList()
    }
  } catch {
    // 忽略
  }
}

async function loadList() {
  if (!modelId.value) return
  loading.value = true
  try {
    const res = await ruleApi.list(modelId.value)
    list.value = res.data || []
  } finally {
    loading.value = false
  }
  loadSchema()
}

function openAdd() {
  editingId.value = null
  name.value = ''
  description.value = ''
  priority.value = 0
  conditions.value = []
  actions.value = []
  showJson.value = false
  addCondition('entity_type')
  addAction()
  dialogVisible.value = true
  loadSchema()
}

async function openEdit(row: Rule) {
  const detail = await ruleApi.detail(row.id)
  const d = detail.data || {}
  const r = d.rule || {}
  editingId.value = row.id
  name.value = r.name || row.name || ''
  description.value = r.description || row.description || ''
  priority.value = r.priority ?? row.priority ?? 0
  conditions.value = (d.conditions || []).map(fromDetail)
  actions.value = (d.actions || []).map((a: any) => ({
    uid: nextUid(),
    kind: (a.kind === 'derive_relation' ? 'derive_relation' : 'recommend') as ActionKind,
    content: a.content || '',
    head: norm(a.head || ''),
    predicate: a.predicate || '',
    tail: norm(a.tail || ''),
    confidence: a.confidence ?? 0.9
  }))
  if (!conditions.value.length) addCondition('entity_type')
  if (!actions.value.length) addAction()
  showJson.value = false
  dialogVisible.value = true
  loadSchema()
}

/* ============ 提交 ============ */

async function handleSubmit() {
  if (problems.value.length) {
    ElMessage.warning(problems.value[0])
    return
  }
  if (!modelId.value) {
    ElMessage.warning('请先选择图谱模型')
    return
  }
  submitting.value = true
  try {
    if (editingId.value) {
      await ruleApi.update({
        id: editingId.value,
        name: name.value.trim(),
        description: description.value,
        priority: priority.value,
        conditions: buildConditions(),
        actions: buildActions()
      })
      ElMessage.success('已保存')
    } else {
      await ruleApi.add({
        modelId: modelId.value,
        name: name.value.trim(),
        description: description.value,
        priority: priority.value,
        enabled: 1,
        conditions: buildConditions(),
        actions: buildActions()
      })
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    loadList()
  } finally {
    submitting.value = false
  }
}

async function toggleEnabled(row: Rule) {
  try {
    await ruleApi.update({ id: row.id, enabled: row.enabled })
    ElMessage.success(row.enabled ? '已启用' : '已停用')
  } catch {
    row.enabled = row.enabled ? 0 : 1
  }
}

async function handleDelete(row: Rule) {
  try {
    await ElMessageBox.confirm(`确定删除规则「${row.name}」？`, '删除规则', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
    await ruleApi.delete(row.id)
    ElMessage.success('已删除')
    loadList()
  } catch {
    // 取消
  }
}

onMounted(() => {
  loadModels()
})
</script>

<style scoped>
.toolbar {
  padding: 14px 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid var(--border-2);
  background: #fbfcfd;
  border-radius: var(--r-lg) var(--r-lg) 0 0;
}
.toolbar-left,
.toolbar-right {
  display: flex;
  gap: 8px;
  align-items: center;
}
.tool-label {
  font-size: 12px;
  color: var(--text-3);
}
.table-wrap {
  padding: 4px 12px 8px;
}
.empty-state {
  padding: 48px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}
.empty-title {
  font-size: 14px;
  font-weight: 500;
  color: var(--text-2);
  margin-top: 6px;
}
.empty-desc {
  font-size: 12px;
  color: var(--text-3);
}

/* ============ 编辑器布局 ============ */

.editor-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 372px;
}
.editor-main {
  padding: 22px 24px 26px;
  max-height: calc(90vh - 150px);
  overflow-y: auto;
}
.editor-aside {
  border-left: 1px solid var(--border-2);
  background: var(--bg-soft);
  padding: 20px;
  max-height: calc(90vh - 150px);
  overflow-y: auto;
}

/* ============ 基本信息 ============ */

.name-row {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}
.name-input {
  flex: 1;
}
.priority-box {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}
.mini-label {
  font-size: 12px;
  color: var(--text-3);
  white-space: nowrap;
}
.priority-input {
  width: 72px;
}
.field-hint {
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-3);
  line-height: 1.5;
}

/* ============ 分区 ============ */

.sec {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px dashed var(--border-1);
}
.sec-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 14px;
}
.sec-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-1);
}
.sec-hint {
  font-size: 12px;
  color: var(--text-3);
}
.sec-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--text-3);
}

/* ============ 条件链 ============ */

.chain-item {
  display: block;
}
.chain-row {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: 10px;
}
.rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 4px;
}
.idx {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 1px solid var(--border-1);
  background: #fff;
  color: var(--text-3);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-variant-numeric: tabular-nums;
  flex: none;
}
.rail-line {
  width: 1px;
  flex: 1;
  min-height: 14px;
  background: var(--border-1);
  margin-top: 4px;
}
.cond-body {
  border: 1px solid var(--border-1);
  border-radius: var(--r-md);
  background: #fff;
  padding: 10px 12px 12px;
  transition: border-color var(--t-fast), box-shadow var(--t-fast);
}
.cond-body:hover {
  border-color: #cdd6ea;
}
.cond-body.is-error {
  border-color: #f3b5b5;
}
.cond-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.kind-tabs {
  display: flex;
  gap: 2px;
  padding: 2px;
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  border-radius: var(--r-sm);
}
.kind-tab {
  border: none;
  background: transparent;
  padding: 3px 10px;
  border-radius: 4px;
  font-size: 12px;
  color: var(--text-3);
  cursor: pointer;
  transition: background var(--t-fast), color var(--t-fast);
  font-family: inherit;
}
.kind-tab:hover {
  color: var(--text-2);
}
.kind-tab.active {
  background: #fff;
  color: var(--brand-primary);
  font-weight: 500;
  box-shadow: 0 1px 2px rgba(0, 21, 41, 0.08);
}
.kind-tab:focus-visible {
  outline: 2px solid var(--brand-primary);
  outline-offset: 1px;
}
.row-del {
  border: none;
  background: transparent;
  color: var(--text-4);
  cursor: pointer;
  padding: 4px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: color var(--t-fast), background var(--t-fast);
}
.row-del:hover {
  color: #f56565;
  background: #fff0f0;
}
.row-del:focus-visible {
  outline: 2px solid var(--brand-primary);
  outline-offset: 1px;
}
.fields {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}
.f {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.f-label {
  font-size: 12px;
  color: var(--text-3);
  white-space: nowrap;
}
.f-note {
  font-size: 12px;
  color: var(--text-4);
}
.w-var {
  width: 118px;
}
.w-type {
  width: 160px;
}
.entity-alias {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.entity-alias.is-pending {
  background: var(--bg-soft);
  color: var(--text-3);
  font-weight: 400;
}
.entity-ref {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-1);
  white-space: nowrap;
}
.w-attr {
  width: 130px;
}
.w-op {
  width: 88px;
}
.w-value {
  width: 128px;
}
.w-pred {
  width: 140px;
}
.w-date {
  width: 136px;
}
.w-conf {
  width: 68px;
}
.and-row {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: 10px;
}
.and-row .and-pill {
  grid-column: 1;
  justify-self: center;
  margin: 5px 0;
}
.and-pill {
  font-size: 11px;
  color: var(--text-3);
  border: 1px solid var(--border-1);
  background: #fff;
  border-radius: 999px;
  padding: 0 7px;
  line-height: 16px;
}
.add-line {
  margin-top: 12px;
  width: 100%;
  padding: 9px;
  border: 1px dashed var(--border-1);
  border-radius: var(--r-md);
  background: transparent;
  color: var(--text-3);
  font-size: 13px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-family: inherit;
  transition: color var(--t-fast), border-color var(--t-fast), background var(--t-fast);
}
.add-line:hover {
  color: var(--brand-primary);
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}
.add-line:focus-visible {
  outline: 2px solid var(--brand-primary);
  outline-offset: 1px;
}

/* ============ 动作区 ============ */

.var-insert {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}
.var-chip {
  border: 1px solid var(--border-1);
  background: #fff;
  color: var(--text-2);
  border-radius: 999px;
  padding: 1px 10px;
  font-size: 12px;
  cursor: pointer;
  font-family: inherit;
  transition: color var(--t-fast), border-color var(--t-fast), background var(--t-fast);
}
.var-chip:hover {
  color: var(--brand-primary);
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}
.var-chip:focus-visible {
  outline: 2px solid var(--brand-primary);
  outline-offset: 1px;
}

/* ============ 预览栏 ============ */

.aside-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.aside-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
}
.aside-stat {
  font-size: 11px;
  color: var(--text-3);
  font-variant-numeric: tabular-nums;
}
.preview {
  background: #fff;
  border: 1px solid var(--border-2);
  border-radius: var(--r-md);
  padding: 14px;
  margin-bottom: 16px;
}
.preview-line {
  font-size: 13px;
  line-height: 2;
  color: var(--text-2);
  word-break: break-word;
}
.preview-line + .preview-line {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--border-2);
}
.kw {
  color: var(--text-3);
}
.tok {
  display: inline;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--brand-primary-soft);
  color: #3b55d9;
  font-weight: 500;
}
.op {
  color: var(--text-2);
  font-weight: 500;
}
.muted {
  color: var(--text-4);
  font-size: 12px;
}
.check-block {
  margin-bottom: 16px;
}
.ok-dot {
  font-size: 11px;
  color: #0d9f6e;
  background: #e8f8f1;
  border-radius: 999px;
  padding: 1px 8px;
}
.problem-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.problem-list li {
  font-size: 12px;
  line-height: 1.6;
  color: #b23c3c;
  background: #fdf3f3;
  border: 1px solid #f7dede;
  border-radius: var(--r-sm);
  padding: 6px 9px;
}
.json-block {
  border-top: 1px dashed var(--border-1);
  padding-top: 12px;
}
.json-toggle {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 12px;
  color: var(--text-2);
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 4px;
  font-family: inherit;
}
.json-toggle:hover {
  color: var(--brand-primary);
}
.caret {
  color: var(--text-4);
}
.code {
  margin-top: 10px;
  background: #f7f8fa;
  border: 1px solid var(--border-2);
  border-radius: var(--r-sm);
  padding: 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--text-2);
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 260px;
  overflow: auto;
}

/* ============ 页脚 ============ */

.footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
}
.footer-hint {
  font-size: 12px;
  color: var(--text-3);
}
.footer-actions {
  display: flex;
  gap: 8px;
}

@media (max-width: 900px) {
  .editor-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .editor-aside {
    border-left: none;
    border-top: 1px solid var(--border-2);
    max-height: none;
  }
}
</style>

<style>
.rule-editor-dialog .el-dialog__body {
  padding: 0 !important;
}
.rule-editor-dialog .el-dialog__header {
  padding: 18px 24px 14px !important;
}
.rule-editor-dialog .el-dialog__footer {
  padding: 12px 24px !important;
}
</style>
