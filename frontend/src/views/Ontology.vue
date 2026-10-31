<template>
  <div class="ontology-page">
    <div class="ontology-container">
      <!-- 左侧：本体列表 -->
      <div class="ontology-list-panel">
        <div class="panel-header">
          <span>本体列表</span>
          <el-button type="primary" size="small" @click="showAddOntologyDialog">
            <el-icon><Plus /></el-icon>新建
          </el-button>
        </div>
        <div class="ontology-list">
          <div
            v-for="ont in ontologyList"
            :key="ont.id"
            class="ontology-item"
            :class="{ active: currentOntologyId === ont.id }"
            @click="selectOntology(ont.id)"
          >
            <div class="ont-name">{{ ont.name }}</div>
            <div class="ont-meta">
              <el-tag v-if="ont.domain" size="small" type="info">{{ ont.domain }}</el-tag>
              <span class="ont-desc">{{ ont.description || '暂无描述' }}</span>
            </div>
            <div class="ont-actions" @click.stop>
              <el-button link type="danger" size="small" @click="deleteOntologyItem(ont)">删除</el-button>
            </div>
          </div>
          <el-empty v-if="!ontologyList.length" description="暂无本体，点击新建" :image-size="80" />
        </div>
      </div>

      <!-- 右侧：本体详情（实体类型 + 关系类型） -->
      <div class="ontology-detail-panel" v-if="currentOntologyId">
        <div class="panel-header">
          <span>{{ currentOntology?.name }} - 实体类型</span>
          <el-button type="primary" size="small" @click="showAddEntityDialog">
            <el-icon><Plus /></el-icon>新增实体类型
          </el-button>
        </div>
        <el-table :data="entityTypes" size="small" stripe>
          <el-table-column prop="entityName" label="类型名称" width="120" />
          <el-table-column prop="description" label="描述" />
          <el-table-column label="颜色" width="80">
            <template #default="{ row }">
              <span class="color-dot" :style="{ background: row.color || '#ccc' }"></span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="editEntity(row)">编辑</el-button>
              <el-button link type="danger" size="small" @click="deleteEntity(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="panel-header" style="margin-top: 20px">
          <span>关系类型</span>
          <el-button type="primary" size="small" @click="showAddRelationDialog">
            <el-icon><Plus /></el-icon>新增关系类型
          </el-button>
        </div>
        <el-table :data="relationTypes" size="small" stripe>
          <el-table-column prop="relationName" label="谓词" width="110" />
          <el-table-column prop="description" label="描述" />
          <el-table-column label="源→目标" width="160">
            <template #default="{ row }">
              <span>{{ entityNameMap[row.sourceEntityTypeId] || '任意' }} → {{ entityNameMap[row.targetEntityTypeId] || '任意' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="editRelation(row)">编辑</el-button>
              <el-button link type="danger" size="small" @click="deleteRelation(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="ontology-detail-panel empty" v-else>
        <el-empty description="请选择或新建一个本体" />
      </div>
    </div>

    <!-- 新建/编辑本体弹窗 -->
    <el-dialog v-model="ontologyDialogVisible" :title="editingOntology ? '编辑本体' : '新建本体'" width="420px">
      <el-form :model="ontologyForm" label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="ontologyForm.name" placeholder="如：法律诉讼本体" />
        </el-form-item>
        <el-form-item label="领域">
          <el-input v-model="ontologyForm.domain" placeholder="如：法律、医疗、金融" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="ontologyForm.description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ontologyDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveOntology">确定</el-button>
      </template>
    </el-dialog>

    <!-- 新建/编辑实体类型弹窗 -->
    <el-dialog v-model="entityDialogVisible" :title="editingEntity ? '编辑实体类型' : '新增实体类型'" width="420px">
      <el-form :model="entityForm" label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="entityForm.entityName" placeholder="如：当事人" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="entityForm.description" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="颜色">
          <el-color-picker v-model="entityForm.color" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="entityDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEntity">确定</el-button>
      </template>
    </el-dialog>

    <!-- 新建/编辑关系类型弹窗 -->
    <el-dialog v-model="relationDialogVisible" :title="editingRelation ? '编辑关系类型' : '新增关系类型'" width="460px">
      <el-form :model="relationForm" label-width="80px">
        <el-form-item label="谓词">
          <el-input v-model="relationForm.relationName" placeholder="如：签订" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="relationForm.description" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="源实体">
          <el-select v-model="relationForm.sourceEntityTypeId" placeholder="任意" clearable style="width: 100%">
            <el-option v-for="e in entityTypes" :key="e.id" :label="e.entityName" :value="e.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标实体">
          <el-select v-model="relationForm.targetEntityTypeId" placeholder="任意" clearable style="width: 100%">
            <el-option v-for="e in entityTypes" :key="e.id" :label="e.entityName" :value="e.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="relationDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveRelation">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ontologyApi } from '@/api'

const ontologyList = ref<any[]>([])
const currentOntologyId = ref<number | string | null>(null)
const entityTypes = ref<any[]>([])
const relationTypes = ref<any[]>([])

const currentOntology = computed(() => ontologyList.value.find(o => o.id === currentOntologyId.value))
const entityNameMap = computed(() => {
  const m: Record<string, string> = {}
  entityTypes.value.forEach(e => { m[e.id] = e.entityName })
  return m
})

// 本体弹窗
const ontologyDialogVisible = ref(false)
const editingOntology = ref<any>(null)
const ontologyForm = ref({ name: '', domain: '', description: '' })

// 实体类型弹窗
const entityDialogVisible = ref(false)
const editingEntity = ref<any>(null)
const entityForm = ref({ entityName: '', description: '', color: '' })

// 关系类型弹窗
const relationDialogVisible = ref(false)
const editingRelation = ref<any>(null)
const relationForm = ref({ relationName: '', description: '', sourceEntityTypeId: null as any, targetEntityTypeId: null as any })

async function loadOntologies() {
  const res: any = await ontologyApi.list()
  ontologyList.value = res.data || []
}

async function deleteOntologyItem(ont: any) {
  await ElMessageBox.confirm(
    `确定删除本体「${ont.name}」？该操作会级联删除其下所有实体类型和关系类型，且不可恢复。`,
    '提示',
    { type: 'warning' }
  )
  await ontologyApi.delete(ont.id)
  ElMessage.success('已删除')
  if (currentOntologyId.value === ont.id) {
    currentOntologyId.value = null
  }
  loadOntologies()
}

async function selectOntology(id: number | string) {
  currentOntologyId.value = id
  await loadEntityTypes()
  await loadRelationTypes()
}

async function loadEntityTypes() {
  if (!currentOntologyId.value) return
  const res: any = await ontologyApi.entityTypes(currentOntologyId.value)
  entityTypes.value = res.data || []
}

async function loadRelationTypes() {
  if (!currentOntologyId.value) return
  const res: any = await ontologyApi.relationTypes(currentOntologyId.value)
  relationTypes.value = res.data || []
}

// ---- 本体 ----
function showAddOntologyDialog() {
  editingOntology.value = null
  ontologyForm.value = { name: '', domain: '', description: '' }
  ontologyDialogVisible.value = true
}

async function saveOntology() {
  if (!ontologyForm.value.name.trim()) {
    ElMessage.warning('请输入本体名称')
    return
  }
  if (editingOntology.value) {
    await ontologyApi.update({ id: editingOntology.value.id, ...ontologyForm.value })
    ElMessage.success('更新成功')
  } else {
    await ontologyApi.add(ontologyForm.value)
    ElMessage.success('创建成功')
  }
  ontologyDialogVisible.value = false
  await loadOntologies()
}

// ---- 实体类型 ----
function showAddEntityDialog() {
  editingEntity.value = null
  entityForm.value = { entityName: '', description: '', color: '' }
  entityDialogVisible.value = true
}

function editEntity(row: any) {
  editingEntity.value = row
  entityForm.value = { entityName: row.entityName, description: row.description, color: row.color }
  entityDialogVisible.value = true
}

async function saveEntity() {
  if (!entityForm.value.entityName.trim()) {
    ElMessage.warning('请输入实体类型名称')
    return
  }
  if (editingEntity.value) {
    await ontologyApi.updateEntityType(editingEntity.value.id, entityForm.value)
    ElMessage.success('更新成功')
  } else {
    await ontologyApi.addEntityType({ ontologyId: currentOntologyId.value!, ...entityForm.value })
    ElMessage.success('创建成功')
  }
  entityDialogVisible.value = false
  await loadEntityTypes()
}

async function deleteEntity(row: any) {
  await ElMessageBox.confirm(`确定删除实体类型「${row.entityName}」？`, '提示', { type: 'warning' })
  await ontologyApi.deleteEntityType(row.id)
  ElMessage.success('已删除')
  await loadEntityTypes()
  await loadRelationTypes()
}

// ---- 关系类型 ----
function showAddRelationDialog() {
  editingRelation.value = null
  relationForm.value = { relationName: '', description: '', sourceEntityTypeId: null, targetEntityTypeId: null }
  relationDialogVisible.value = true
}

function editRelation(row: any) {
  editingRelation.value = row
  relationForm.value = {
    relationName: row.relationName,
    description: row.description,
    sourceEntityTypeId: row.sourceEntityTypeId,
    targetEntityTypeId: row.targetEntityTypeId,
  }
  relationDialogVisible.value = true
}

async function saveRelation() {
  if (!relationForm.value.relationName.trim()) {
    ElMessage.warning('请输入关系谓词')
    return
  }
  if (editingRelation.value) {
    await ontologyApi.updateRelationType(editingRelation.value.id, relationForm.value)
    ElMessage.success('更新成功')
  } else {
    await ontologyApi.addRelationType({ ontologyId: currentOntologyId.value!, ...relationForm.value })
    ElMessage.success('创建成功')
  }
  relationDialogVisible.value = false
  await loadRelationTypes()
}

async function deleteRelation(row: any) {
  await ElMessageBox.confirm(`确定删除关系类型「${row.relationName}」？`, '提示', { type: 'warning' })
  await ontologyApi.deleteRelationType(row.id)
  ElMessage.success('已删除')
  await loadRelationTypes()
}

onMounted(() => {
  loadOntologies()
})
</script>

<style scoped>
.ontology-page {
  padding: 16px;
  height: 100%;
}
.ontology-container {
  display: flex;
  gap: 16px;
  height: calc(100vh - 110px);
}
.ontology-list-panel {
  width: 280px;
  flex-shrink: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
}
.ontology-detail-panel {
  flex: 1;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  padding: 16px;
  overflow-y: auto;
}
.ontology-detail-panel.empty {
  display: flex;
  align-items: center;
  justify-content: center;
}
.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  font-weight: 600;
}
.ontology-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}
.ontology-item {
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  margin-bottom: 4px;
  transition: background 0.15s;
  position: relative;
}
.ontology-item:hover {
  background: var(--el-fill-color-light);
}
.ontology-item.active {
  background: var(--el-color-primary-light-9);
}
.ont-actions {
  position: absolute;
  top: 6px;
  right: 8px;
  display: none;
}
.ontology-item:hover .ont-actions {
  display: block;
}
.ont-name {
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 4px;
}
.ont-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.ont-desc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.color-dot {
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 1px solid var(--el-border-color);
}
</style>
