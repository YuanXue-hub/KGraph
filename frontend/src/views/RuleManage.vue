<template>
  <div class="page-container">
    <div class="kg-card">
      <!-- 工具栏 -->
      <div class="toolbar">
        <div class="toolbar-left">
          <el-select
            v-model="modelId"
            placeholder="选择图谱模型"
            style="width: 280px"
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
          <el-button type="primary" :disabled="!modelId" @click="openAdd">新建规则</el-button>
        </div>
      </div>

      <!-- 表格 -->
      <div class="table-wrap">
        <el-table v-loading="loading" :data="list" style="width: 100%">
          <el-table-column prop="name" label="规则名称" min-width="160" />
          <el-table-column prop="description" label="描述" min-width="220" show-overflow-tooltip />
          <el-table-column prop="priority" label="优先级" width="90" align="center" />
          <el-table-column label="启用" width="90" align="center">
            <template #default="{ row }">
              <el-switch v-model="row.enabled" :active-value="1" :inactive-value="0" @change="toggleEnabled(row)" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="160" align="center" fixed="right">
            <template #default="{ row }">
              <el-button size="small" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" type="danger" @click="handleDelete(row)">删除</el-button>
            </template>
          </el-table-column>

          <template #empty>
            <div class="empty-state">
              <el-icon :size="40" color="#c9cdd4"><SetUp /></el-icon>
              <p class="empty-title">暂无规则</p>
              <p class="empty-desc">选择图谱模型后点击「新建规则」配置战法/判定规则</p>
            </div>
          </template>
        </el-table>
      </div>
    </div>

    <!-- 新建/编辑对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="isEdit ? '编辑规则' : '新建规则'"
      width="760px"
      top="5vh"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="规则名称" prop="name">
              <el-input v-model="form.name" placeholder="如：外部威胁目标拦截" maxlength="100" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="优先级" prop="priority">
              <el-input-number v-model="form.priority" :min="0" :max="999" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" :rows="2" placeholder="规则描述" maxlength="500" />
        </el-form-item>

        <!-- 条件列表 -->
        <el-form-item label="条件">
          <div class="cond-list">
            <div v-for="(c, i) in form.conditions" :key="i" class="cond-row">
              <el-select v-model="c.kind" style="width: 130px" @change="onCondKindChange(c)">
                <el-option label="实体类型" value="entity_type" />
                <el-option label="属性比较" value="property" />
                <el-option label="关系存在" value="relation" />
                <el-option label="时态约束" value="temporal" />
              </el-select>
              <el-input v-model="c.varName" placeholder="变量如 ?t" style="width: 100px" />
              <el-input
                v-model="c.params"
                placeholder='参数 JSON，如 {"type":"作战平台"}'
                style="flex: 1"
                class="mono"
              />
              <el-button :icon="Delete" circle text type="danger" @click="form.conditions.splice(i, 1)" />
            </div>
            <el-button size="small" :icon="Plus" @click="addCondition">添加条件</el-button>
          </div>
        </el-form-item>

        <!-- 动作列表 -->
        <el-form-item label="动作">
          <div class="cond-list">
            <div v-for="(a, i) in form.actions" :key="i" class="cond-row">
              <el-select v-model="a.kind" style="width: 130px">
                <el-option label="即时建议" value="recommend" />
                <el-option label="推导关系" value="derive_relation" />
              </el-select>
              <template v-if="a.kind === 'recommend'">
                <el-input v-model="a.content" placeholder="建议文案，含 ?t 占位符" style="flex: 1" />
              </template>
              <template v-else>
                <el-input v-model="a.head" placeholder="头 ?t" style="width: 90px" />
                <el-input v-model="a.predicate" placeholder="谓词" style="width: 110px" />
                <el-input v-model="a.tail" placeholder="尾 ?asset" style="width: 110px" />
                <el-input-number v-model="a.confidence" :min="0" :max="1" :step="0.1" style="width: 100px" />
              </template>
              <el-button :icon="Delete" circle text type="danger" @click="form.actions.splice(i, 1)" />
            </div>
            <el-button size="small" :icon="Plus" @click="addAction">添加动作</el-button>
          </div>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Refresh, Delete, Plus } from '@element-plus/icons-vue'
import { ruleApi, modelApi, type RuleConditionItem, type RuleActionItem } from '@/api'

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
const isEdit = ref(false)
const submitting = ref(false)
const formRef = ref<FormInstance>()

interface CondForm { kind: string; varName: string; params: string }
interface ActionForm { kind: string; content: string; head: string; predicate: string; tail: string; confidence: number }

const form = ref({
  id: 0,
  name: '',
  description: '',
  priority: 0,
  conditions: [] as CondForm[],
  actions: [] as ActionForm[]
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入规则名称', trigger: 'blur' }]
}

const COND_PARAM_EXAMPLES: Record<string, string> = {
  entity_type: '{"type":"作战平台"}',
  property: '{"attr":"side","op":"=","value":"中国"}',
  relation: '{"head":"?t","predicate":"威胁","tail":"?asset","direction":"out"}',
  temporal: '{"as_of":"2026"}'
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
}

function openAdd() {
  isEdit.value = false
  form.value = { id: 0, name: '', description: '', priority: 0, conditions: [], actions: [] }
  addCondition()
  addAction()
  dialogVisible.value = true
}

async function openEdit(row: Rule) {
  isEdit.value = true
  const detail = await ruleApi.detail(row.id)
  const d = detail.data || {}
  form.value = {
    id: row.id,
    name: d.rule?.name || row.name,
    description: d.rule?.description || row.description,
    priority: d.rule?.priority ?? row.priority,
    conditions: (d.conditions || []).map((c: any) => ({
      kind: c.kind,
      varName: c.varName || '',
      params: c.params || ''
    })),
    actions: (d.actions || []).map((a: any) => ({
      kind: a.kind,
      content: a.content || '',
      head: a.head || '',
      predicate: a.predicate || '',
      tail: a.tail || '',
      confidence: a.confidence ?? 1
    }))
  }
  dialogVisible.value = true
}

function onCondKindChange(c: CondForm) {
  c.params = COND_PARAM_EXAMPLES[c.kind] || ''
}

function addCondition() {
  form.value.conditions.push({ kind: 'entity_type', varName: '?t', params: '{"type":"作战平台"}' })
}

function addAction() {
  form.value.actions.push({ kind: 'recommend', content: '', head: '?t', predicate: '', tail: '?asset', confidence: 1 })
}

function buildConditions(): RuleConditionItem[] {
  return form.value.conditions.map((c, i) => ({
    kind: c.kind,
    varName: c.varName,
    params: c.params,
    sortOrder: i + 1
  }))
}

function buildActions(): RuleActionItem[] {
  return form.value.actions.map((a) => ({
    kind: a.kind,
    content: a.content,
    confidence: a.confidence,
    head: a.head,
    predicate: a.predicate,
    tail: a.tail
  }))
}

async function handleSubmit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    if (isEdit.value) {
      await ruleApi.update({
        id: form.value.id,
        name: form.value.name,
        description: form.value.description,
        priority: form.value.priority,
        conditions: buildConditions(),
        actions: buildActions()
      })
      ElMessage.success('编辑成功')
    } else {
      await ruleApi.add({
        modelId: modelId.value as number,
        name: form.value.name,
        description: form.value.description,
        priority: form.value.priority,
        enabled: 1,
        conditions: buildConditions(),
        actions: buildActions()
      })
      ElMessage.success('创建成功')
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
    await ElMessageBox.confirm(`确定要删除规则「${row.name}」吗？`, '提示', { type: 'warning' })
    await ruleApi.delete(row.id)
    ElMessage.success('删除成功')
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
  padding: 16px 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid var(--border-2);
  background: #fbfcfd;
  border-radius: var(--r-lg) var(--r-lg) 0 0;
}
.toolbar-left, .toolbar-right { display: flex; gap: 8px; align-items: center; }
.table-wrap { padding: 4px 12px 8px; }
.cond-list { width: 100%; display: flex; flex-direction: column; gap: 8px; }
.cond-row { display: flex; gap: 8px; align-items: center; }
.mono :deep(input) { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
.empty-state { padding: 48px 20px; display: flex; flex-direction: column; align-items: center; gap: 8px; }
.empty-title { font-size: 14px; font-weight: 500; color: var(--text-2); margin-top: 8px; }
.empty-desc { font-size: 12px; color: var(--text-3); }
</style>
