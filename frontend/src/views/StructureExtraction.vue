<template>
  <div class="structure-page">
  <ExtractionLayout
    theme-color="#e6a23c"
    config-title="抽取配置"
    result-title="数据预览与结果"
    history-title="抽取历史记录"
    :show-mapping="showMapping"
  >
    <!-- 抽取配置面板头部右侧：上传文件按钮 -->
    <template #config-extra>
      <el-upload
        ref="uploadRef"
        :auto-upload="true"
        :show-file-list="false"
        :http-request="handleUpload"
        accept=".csv,.xlsx,.xls"
        :disabled="!modelId"
      >
        <el-button :disabled="!modelId" :loading="uploading">
          上传文件
        </el-button>
      </el-upload>
    </template>

    <template #config>
      <el-form label-width="100px" class="ext-form">
        <el-form-item label="所属项目">
          <el-select
            v-model="projectId"
            placeholder="选择项目"
            filterable
            style="width: 100%"
            @change="onProjectChange"
          >
            <el-option v-for="p in projects" :key="p.id" :label="p.projectName" :value="p.id" />
          </el-select>
        </el-form-item>

        <el-form-item label="图谱模型">
          <el-select
            v-model="modelId"
            placeholder="请先选择项目"
            filterable
            style="width: 100%"
            @change="onModelChange"
          >
            <el-option v-for="m in models" :key="m.id" :label="m.modelName" :value="m.id" />
          </el-select>
        </el-form-item>

        <el-form-item label="本体模型">
          <el-select
            v-model="ontologyId"
            placeholder="选择本体模型（可选）"
            filterable
            clearable
            style="width: 100%"
            @change="onOntologyChange"
          >
            <el-option v-for="o in ontologies" :key="o.id" :label="o.name" :value="o.id" />
          </el-select>
        </el-form-item>
      </el-form>

      <div class="config-actions">
        <el-button size="small" class="mapping-entry-btn" :disabled="!fileInfo" @click="showMapping = !showMapping">
          字段映射<span v-if="mappingSummary" class="mapping-entry-count">{{ mappingSummary }}</span>
        </el-button>
      </div>
    </template>

    <!-- 中部映射面板头部右侧：智能映射按钮 -->
    <template #mapping-extra>
      <el-button type="primary" class="smart-map-btn" :icon="Connection" :loading="smartMapping" :disabled="!fileInfo" title="根据列名与所选类型自动生成映射建议" @click="handleSmartMap">
        智能映射
      </el-button>
    </template>

    <!-- 中部横排字段映射区（点击「字段映射」后展开） -->
    <template #mapping>
      <div v-if="fileInfo && modelSchema" class="mapping-layout">
        <el-row :gutter="16" class="mapping-grid">
          <el-col :span="12">
            <!-- 实体映射 -->
            <div class="mapping-section">
              <div class="section-header">
                <h4 class="ext-section-title">实体映射</h4>
                <el-button :icon="Plus" @click="addEntityMapping">
                  添加实体映射
                </el-button>
              </div>

          <div v-for="(em, idx) in entityMappings" :key="'e' + idx" class="mapping-block entity-block">
            <div class="mapping-block-header" :class="{ 'is-collapsed': isEntityCollapsed(idx) }" @click="toggleEntity(idx)">
              <span class="mapping-index">
                <el-icon class="collapse-arrow" :class="{ expanded: !isEntityCollapsed(idx) }"><Right /></el-icon>
                <i class="mapping-dot"></i>
                <template v-if="isEntityCollapsed(idx) && em.entityTypeName && em.nameColumn">
                  <span class="summary-type">{{ em.entityTypeName }}</span>
                  <span class="summary-link">←</span>
                  <span class="summary-col">{{ em.nameColumn }}</span>
                  <span v-if="em.propertyMappings && em.propertyMappings.length" class="summary-props">{{ em.propertyMappings.length }} 属性</span>
                </template>
                <template v-else>实体映射 {{ idx + 1 }}</template>
              </span>
              <el-button text type="danger" :icon="Delete" title="删除此映射" @click.stop="entityMappings.splice(idx, 1)" />
            </div>

            <div v-show="!isEntityCollapsed(idx)" class="mapping-block-body">
              <el-row :gutter="8">
                <el-col :span="12">
                  <el-form-item label="名称列" label-width="80px">
                    <el-select v-model="em.nameColumn" placeholder="选择名称列" filterable style="width: 100%">
                      <el-option v-for="col in fileInfo.columns" :key="col" :label="col" :value="col" />
                    </el-select>
                  </el-form-item>
                </el-col>
                <el-col :span="12">
                  <el-form-item label="实体类型" label-width="80px">
                    <el-select
                      v-model="em.entityTypeName"
                      placeholder="选择或输入实体类型"
                      filterable
                      allow-create
                      default-first-option
                      style="width: 100%"
                      @change="onEntityTypeChange(idx)"
                    >
                      <el-option
                        v-for="et in entityTypeOptions"
                        :key="et.id"
                        :label="et.entityName"
                        :value="et.entityName"
                      />
                    </el-select>
                  </el-form-item>
                </el-col>
              </el-row>

              <div v-if="em.propertyMappings && em.propertyMappings.length" class="prop-mappings">
                <div class="prop-mappings-title">属性映射</div>
                <div v-for="(pm, pidx) in em.propertyMappings" :key="'ep' + pidx" class="prop-row">
                  <el-select v-model="pm.sourceColumn" placeholder="源列" filterable style="width: 42%">
                    <el-option v-for="col in fileInfo.columns" :key="col" :label="col" :value="col" />
                  </el-select>
                  <el-icon class="arrow-icon"><Right /></el-icon>
                  <el-select
                    v-model="pm.targetProperty"
                    placeholder="选择或输入目标属性"
                    filterable
                    allow-create
                    default-first-option
                    style="width: 42%"
                  >
                    <el-option
                      v-for="prop in getEntityProperties(em.entityTypeName)"
                      :key="prop.propertyName"
                      :label="prop.propertyName"
                      :value="prop.propertyName"
                    />
                  </el-select>
                  <el-button text type="danger" :icon="Delete" title="删除" @click="em.propertyMappings.splice(pidx, 1)" />
                </div>
              </div>
              <el-button :icon="Plus" @click="addPropertyMapping(em, idx, 'entity')">
                添加属性映射
              </el-button>
            </div>
          </div>
            </div>
          </el-col>

          <el-col :span="12">
            <!-- 关系映射 -->
            <div class="mapping-section">
              <div class="section-header">
                <h4 class="ext-section-title">关系映射</h4>
                <el-button :icon="Plus" @click="addRelationMapping">
                  添加关系映射
                </el-button>
              </div>

          <div v-for="(rm, idx) in relationMappings" :key="'r' + idx" class="mapping-block relation-block">
            <div class="mapping-block-header" :class="{ 'is-collapsed': isRelationCollapsed(idx) }" @click="toggleRelation(idx)">
              <span class="mapping-index">
                <el-icon class="collapse-arrow" :class="{ expanded: !isRelationCollapsed(idx) }"><Right /></el-icon>
                <i class="mapping-dot"></i>
                <template v-if="isRelationCollapsed(idx) && rm.relationTypeName && rm.headNameColumn && rm.tailNameColumn">
                  <span class="summary-type">{{ rm.relationTypeName }}</span>
                  <span class="summary-link">：</span>
                  <span class="summary-col">{{ rm.headNameColumn }}</span>
                  <span class="summary-link">→</span>
                  <span class="summary-col">{{ rm.tailNameColumn }}</span>
                </template>
                <template v-else>关系映射 {{ idx + 1 }}</template>
              </span>
              <el-button text type="danger" :icon="Delete" title="删除此映射" @click.stop="relationMappings.splice(idx, 1)" />
            </div>

            <div v-show="!isRelationCollapsed(idx)" class="mapping-block-body">
              <el-form-item label="关系类型" label-width="80px">
                <el-select
                  v-model="rm.relationTypeName"
                  placeholder="选择或输入关系类型"
                  filterable
                  allow-create
                  default-first-option
                  style="width: 100%"
                  @change="onRelationTypeSelect(idx, $event)"
                >
                  <el-option
                    v-for="rt in relationTypeOptions"
                    :key="rt.id"
                    :label="`${rt.relationName} (${rt.sourceEntityName} → ${rt.targetEntityName})`"
                    :value="rt.relationName"
                  />
                </el-select>
              </el-form-item>
              <el-row :gutter="8">
                <el-col :span="12">
                  <el-form-item label="头实体列" label-width="80px">
                    <el-select v-model="rm.headNameColumn" placeholder="头实体名称列" filterable style="width: 100%">
                      <el-option v-for="col in fileInfo.columns" :key="col" :label="col" :value="col" />
                    </el-select>
                  </el-form-item>
                </el-col>
                <el-col :span="12">
                  <el-form-item label="尾实体列" label-width="80px">
                    <el-select v-model="rm.tailNameColumn" placeholder="尾实体名称列" filterable style="width: 100%">
                      <el-option v-for="col in fileInfo.columns" :key="col" :label="col" :value="col" />
                    </el-select>
                  </el-form-item>
                </el-col>
              </el-row>

              <div v-if="rm.propertyMappings && rm.propertyMappings.length" class="prop-mappings">
                <div class="prop-mappings-title">属性映射</div>
                <div v-for="(pm, pidx) in rm.propertyMappings" :key="'rp' + pidx" class="prop-row">
                  <el-select v-model="pm.sourceColumn" placeholder="源列" filterable style="width: 42%">
                    <el-option v-for="col in fileInfo.columns" :key="col" :label="col" :value="col" />
                  </el-select>
                  <el-icon class="arrow-icon"><Right /></el-icon>
                  <el-select
                    v-model="pm.targetProperty"
                    placeholder="选择或输入目标属性"
                    filterable
                    allow-create
                    default-first-option
                    style="width: 42%"
                  >
                    <el-option
                      v-for="prop in getRelationProperties(rm.relationTypeName)"
                      :key="prop.propertyName"
                      :label="prop.propertyName"
                      :value="prop.propertyName"
                    />
                  </el-select>
                  <el-button text type="danger" :icon="Delete" title="删除" @click="rm.propertyMappings.splice(pidx, 1)" />
                </div>
              </div>
              <el-button :icon="Plus" @click="addPropertyMapping(rm, idx, 'relation')">
                添加属性映射
              </el-button>
            </div>
          </div>
            </div>
          </el-col>
        </el-row>

        <div class="mapping-footer">
          <el-button type="primary" :loading="extracting" :disabled="!canExtract" @click="handleExtract">
            完成
          </el-button>
        </div>
      </div>
      <el-empty v-else description="上传文件后可配置字段映射" :image-size="80" />
    </template>

    <!-- 数据预览与结果头部右侧：抽取结束后显示统计标签 -->
    <template #result-extra>
      <div v-if="result" class="ext-stat-tags">
        <el-tag type="primary" effect="plain">实体 {{ result.entities }}</el-tag>
        <el-tag type="success" effect="plain">关系 {{ result.relations }}</el-tag>
        <el-tag type="danger" effect="plain" v-if="result.failed">失败 {{ result.failed }}</el-tag>
        <el-tag type="warning" effect="plain" v-if="result.costTime">耗时 {{ result.costTime }}ms</el-tag>
      </div>
    </template>

    <template #result>
      <el-empty v-if="!fileInfo && !result" description="请上传文件开始抽取" />

      <div v-else class="ext-result">
        <div v-if="fileInfo" class="ext-preview-box">
          <h4 class="ext-section-title">数据预览（共 {{ fileInfo.totalRows }} 行<template v-if="fileInfo.previewRows.length < fileInfo.totalRows">，展示前 {{ fileInfo.previewRows.length }} 行</template>）</h4>
          <el-table :data="pagedPreviewRows" border size="small" style="width: 100%">
            <el-table-column
              v-for="col in fileInfo.columns"
              :key="col"
              :prop="col"
              :label="col"
              min-width="100"
              show-overflow-tooltip
            />
          </el-table>
          <el-pagination
            v-if="fileInfo.previewRows.length > previewPageSize"
            v-model:current-page="previewPage"
            class="ext-preview-pagination"
            :page-size="previewPageSize"
            :total="fileInfo.previewRows.length"
            layout="prev, pager, next, jumper"
            small
          />
        </div>

        <div v-if="result" class="ext-result-box">
          <el-tabs>
            <el-tab-pane :label="`实体列表 (${extractResultEntities.length})`">
              <el-table :data="extractResultEntities" border size="small" max-height="360">
                <el-table-column type="index" width="50" align="center" />
                <el-table-column prop="name" label="实体名称" min-width="130" />
                <el-table-column prop="type" label="类型" width="110" align="center">
                  <template #default="{ row }">
                    <el-tag type="warning" size="small">{{ row.type }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="属性" min-width="220">
                  <template #default="{ row }">
                    <span v-if="!row.properties || !Object.keys(row.properties).length">-</span>
                    <el-tag v-for="(v, k) in row.properties" :key="k" size="small" class="ext-entity-tag">{{ k }}: {{ v }}</el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane :label="`关系列表 (${extractResultRelations.length})`">
              <el-table :data="extractResultRelations" border size="small" max-height="360">
                <el-table-column type="index" width="50" align="center" />
                <el-table-column prop="head" label="头实体" min-width="120">
                  <template #default="{ row }">
                    <span>{{ row.head }}</span>
                    <span v-if="row.headType" class="ext-node-type">（{{ row.headType }}）</span>
                  </template>
                </el-table-column>
                <el-table-column prop="relationType" label="关系" width="110" align="center">
                  <template #default="{ row }">
                    <el-tag type="success" size="small">{{ row.relationType }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="tail" label="尾实体" min-width="120">
                  <template #default="{ row }">
                    <span>{{ row.tail }}</span>
                    <span v-if="row.tailType" class="ext-node-type">（{{ row.tailType }}）</span>
                  </template>
                </el-table-column>
                <el-table-column label="属性" min-width="180">
                  <template #default="{ row }">
                    <span v-if="!row.properties || !Object.keys(row.properties).length">-</span>
                    <el-tag v-for="(v, k) in row.properties" :key="k" size="small" class="ext-entity-tag">{{ k }}: {{ v }}</el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>
          </el-tabs>
        </div>
      </div>
    </template>

    <template #history-extra>
      <el-button :icon="Refresh" @click="loadHistory">刷新</el-button>
    </template>

    <template #history>
      <el-table :data="history" border v-loading="historyLoading" size="small">
        <el-table-column type="index" min-width="50" align="center" />
        <el-table-column prop="extractionType" label="类型" min-width="70" align="center">
          <template #default="{ row }">
            <el-tag :type="extractionTypeColor(row.extractionType)" size="small">{{ row.extractionType || 'STRUCTURE' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="modelId" label="模型ID" min-width="110" align="center" />
        <el-table-column prop="duration" label="耗时(ms)" min-width="90" align="center" />
        <el-table-column prop="status" label="状态" min-width="70" align="center">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="抽取时间" min-width="150">
          <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" min-width="180" align="center">
          <template #default="{ row }">
            <el-button size="small" @click="viewHistory(row)">查看</el-button>
            <el-button size="small" @click="exportExtractionTask(row)">导出</el-button>
            <el-button size="small" type="danger" @click="deleteHistory(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="ext-pagination">
        <el-pagination v-model:current-page="histPage" v-model:page-size="histSize" :total="histTotal" layout="total, prev, pager, next" @current-change="loadHistory" />
      </div>
    </template>
  </ExtractionLayout>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadRequestOptions } from 'element-plus'
import { Plus, Delete, Right, Refresh, Connection } from '@element-plus/icons-vue'
import { projectApi, modelApi, ontologyApi, extractionApi } from '@/api'
import { exportExtractionTask } from '@/utils/export'
import ExtractionLayout from '@/components/ExtractionLayout.vue'

interface Project { id: number | string; projectName: string }
interface ModelInfo { id: number | string; modelName: string }
interface EntityProperty { propertyName: string; propertyType: string }
interface EntityType { id: number | string; entityName: string; properties?: EntityProperty[] }
interface RelationType {
  id: number | string
  relationName: string
  sourceEntityName?: string
  targetEntityName?: string
  properties?: EntityProperty[]
}
interface ModelSchema {
  entityTypes: EntityType[]
  relationTypes: RelationType[]
}
interface OntologyEntityType { id: number | string; entityName: string }
interface OntologyRelationType {
  id: number | string
  relationName: string
  sourceEntityTypeId?: number | string
  targetEntityTypeId?: number | string
}
interface FileInfo {
  fileKey: string
  fileName: string
  columns: string[]
  previewRows: Record<string, string>[]
  totalRows: number
}
interface PropertyMapping { sourceColumn: string; targetProperty: string }
interface EntityMapping {
  entityTypeName: string
  nameColumn: string
  propertyMappings: PropertyMapping[]
}
interface RelationMapping {
  relationTypeName: string
  headNameColumn: string
  tailNameColumn: string
  headEntityTypeName?: string
  tailEntityTypeName?: string
  propertyMappings: PropertyMapping[]
}

interface ResultEntity {
  name: string
  type: string
  properties: Record<string, any>
}
interface ResultRelation {
  relationType: string
  head: string
  headType?: string
  tail: string
  tailType?: string
  properties: Record<string, any>
}
interface ExtractResultData {
  summary: { entities: number; relations: number; failed: number; costTime?: number }
  entities: ResultEntity[]
  relations: ResultRelation[]
}

const projects = ref<Project[]>([])
const models = ref<ModelInfo[]>([])
const projectId = ref<number | string | undefined>()
const modelId = ref<number | string | undefined>()
const modelSchema = ref<ModelSchema | null>(null)
const ontologies = ref<{ id: number | string; name: string }[]>([])
const ontologyId = ref<number | string | undefined>()
const ontologyEntityTypes = ref<OntologyEntityType[]>([])
const ontologyRelationTypes = ref<OntologyRelationType[]>([])
const uploading = ref(false)
const fileInfo = ref<FileInfo | null>(null)
const extracting = ref(false)
const smartMapping = ref(false)
const showMapping = ref(false)
const collapsedEntities = reactive(new Set<number>())
const collapsedRelations = reactive(new Set<number>())
const result = ref<{ entities: number; relations: number; failed: number; costTime?: number } | null>(null)
const previewPage = ref(1)
const previewPageSize = 5
const pagedPreviewRows = computed(() => {
  const rows = fileInfo.value?.previewRows || []
  const start = (previewPage.value - 1) * previewPageSize
  return rows.slice(start, start + previewPageSize)
})

const entityMappings = ref<EntityMapping[]>([])
const relationMappings = ref<RelationMapping[]>([])

const history = ref<any[]>([])
const historyLoading = ref(false)
const histPage = ref(1)
const histSize = ref(10)
const histTotal = ref(0)

const extractResultData = ref<ExtractResultData | null>(null)

const canExtract = computed(() => {
  if (!fileInfo.value || !modelId.value) return false
  return entityMappings.value.length > 0 || relationMappings.value.length > 0
})

const mappingSummary = computed(() => {
  const e = entityMappings.value.filter(m => m.entityTypeName && m.nameColumn).length
  const r = relationMappings.value.filter(m => m.relationTypeName && m.headNameColumn && m.tailNameColumn).length
  const parts: string[] = []
  if (e) parts.push(`${e} 实体`)
  if (r) parts.push(`${r} 关系`)
  return parts.join(' · ')
})

const useOntology = computed(() => !!ontologyId.value)

const entityNameMap = computed<Record<string, string>>(() => {
  const map: Record<string, string> = {}
  for (const et of ontologyEntityTypes.value) {
    map[String(et.id)] = et.entityName
  }
  return map
})

const entityTypeOptions = computed<EntityType[]>(() => {
  if (useOntology.value) {
    return ontologyEntityTypes.value.map(et => ({ id: et.id, entityName: et.entityName }))
  }
  return modelSchema.value?.entityTypes || []
})

const relationTypeOptions = computed<RelationType[]>(() => {
  if (useOntology.value) {
    const nameMap = entityNameMap.value
    return ontologyRelationTypes.value.map(rt => ({
      id: rt.id,
      relationName: rt.relationName,
      sourceEntityName: nameMap[String(rt.sourceEntityTypeId)] || '任意',
      targetEntityName: nameMap[String(rt.targetEntityTypeId)] || '任意',
    }))
  }
  return modelSchema.value?.relationTypes || []
})

const extractResultEntities = computed<ResultEntity[]>(() => extractResultData.value?.entities || [])
const extractResultRelations = computed<ResultRelation[]>(() => extractResultData.value?.relations || [])

async function loadProjects() {
  const res = await projectApi.list({ pageNum: 1, pageSize: 100 })
  projects.value = res.data?.records || res.data || []
}

async function loadOntologies() {
  const res = await ontologyApi.list()
  ontologies.value = res.data || []
}

async function onOntologyChange() {
  ontologyEntityTypes.value = []
  ontologyRelationTypes.value = []
  // 类型来源切换后，旧的映射已失效
  entityMappings.value = []
  relationMappings.value = []
  if (!ontologyId.value) return
  try {
    const [etRes, rtRes] = await Promise.all([
      ontologyApi.entityTypes(ontologyId.value),
      ontologyApi.relationTypes(ontologyId.value),
    ])
    ontologyEntityTypes.value = etRes.data || []
    ontologyRelationTypes.value = rtRes.data || []
  } catch {
    ElMessage.warning('获取本体类型失败')
  }
}

async function onProjectChange() {
  models.value = []
  modelId.value = undefined
  modelSchema.value = null
  if (!projectId.value) return
  const res = await modelApi.list(projectId.value)
  models.value = res.data?.records || res.data || []
}

async function onModelChange() {
  modelSchema.value = null
  clearFile()
  if (!modelId.value) return
  try {
    const res = await modelApi.detail(modelId.value as number)
    const data = res.data
    modelSchema.value = {
      entityTypes: data?.entityTypes || [],
      relationTypes: (data?.relationTypes || []).map((rt: any) => ({
        ...rt,
        sourceEntityName: rt.sourceEntityName || rt.sourceEntity,
        targetEntityName: rt.targetEntityName || rt.targetEntity,
      })),
    }
  } catch {
    ElMessage.warning('获取模型详情失败')
  }
}

async function handleUpload(options: UploadRequestOptions) {
  const file = options.file as File
  if (!file) return
  uploading.value = true
  result.value = null
  extractResultData.value = null
  try {
    const res = await extractionApi.structureParse(file)
    fileInfo.value = res.data
    previewPage.value = 1
    ElMessage.success(`文件解析成功，共 ${res.data.totalRows} 行`)
  } catch {
    ElMessage.error('文件上传解析失败')
  } finally {
    uploading.value = false
  }
}

function clearFile() {
  fileInfo.value = null
  result.value = null
  extractResultData.value = null
  entityMappings.value = []
  relationMappings.value = []
}

function getEntityProperties(entityTypeName: string): EntityProperty[] {
  if (useOntology.value) return [] // 本体实体类型无属性定义，属性名由用户自由输入
  const et = modelSchema.value?.entityTypes.find(e => e.entityName === entityTypeName)
  return et?.properties || []
}

function getRelationProperties(relationTypeName: string): EntityProperty[] {
  if (useOntology.value) return [] // 本体关系类型无属性定义，属性名由用户自由输入
  const rt = modelSchema.value?.relationTypes.find(r => r.relationName === relationTypeName)
  return rt?.properties || []
}

async function handleSmartMap() {
  if (!fileInfo.value) return
  smartMapping.value = true
  try {
    const res = await extractionApi.autoMap({
      columns: fileInfo.value.columns,
      previewRows: fileInfo.value.previewRows,
      entityTypes: entityTypeOptions.value.map(et => et.entityName),
      relationTypes: relationTypeOptions.value.map(rt => ({
        relationName: rt.relationName,
        sourceEntityName: rt.sourceEntityName || '',
        targetEntityName: rt.targetEntityName || '',
      })),
    })
    const data = res.data || {}
    entityMappings.value = (data.entityMappings || []).map((em: any) => ({
      entityTypeName: em.entityTypeName,
      nameColumn: em.nameColumn,
      propertyMappings: em.propertyMappings || [],
    }))
    relationMappings.value = (data.relationMappings || []).map((rm: any) => {
      const rt = relationTypeOptions.value.find(r => r.relationName === rm.relationTypeName)
      return {
        relationTypeName: rm.relationTypeName,
        headNameColumn: rm.headNameColumn,
        tailNameColumn: rm.tailNameColumn,
        headEntityTypeName: rt?.sourceEntityName || '',
        tailEntityTypeName: rt?.targetEntityName || '',
        propertyMappings: [],
      }
    })
    if (!entityMappings.value.length && !relationMappings.value.length) {
      ElMessage.info('未识别出可用的映射，请手动配置')
    } else {
      collapsedEntities.clear()
      collapsedRelations.clear()
      entityMappings.value.forEach((_, i) => collapsedEntities.add(i))
      relationMappings.value.forEach((_, i) => collapsedRelations.add(i))
      ElMessage.success('智能映射完成，请确认后开始抽取')
    }
  } catch {
    ElMessage.error('智能映射失败，请稍后重试')
  } finally {
    smartMapping.value = false
  }
}

function isEntityCollapsed(idx: number) {
  return collapsedEntities.has(idx)
}
function isRelationCollapsed(idx: number) {
  return collapsedRelations.has(idx)
}
function toggleEntity(idx: number) {
  collapsedEntities.has(idx) ? collapsedEntities.delete(idx) : collapsedEntities.add(idx)
}
function toggleRelation(idx: number) {
  collapsedRelations.has(idx) ? collapsedRelations.delete(idx) : collapsedRelations.add(idx)
}

function addEntityMapping() {
  entityMappings.value.push({
    entityTypeName: '',
    nameColumn: '',
    propertyMappings: [],
  })
  collapsedEntities.delete(entityMappings.value.length - 1)
}

function addRelationMapping() {
  relationMappings.value.push({
    relationTypeName: '',
    headNameColumn: '',
    tailNameColumn: '',
    propertyMappings: [],
  })
  collapsedRelations.delete(relationMappings.value.length - 1)
}

function addPropertyMapping(target: EntityMapping | RelationMapping, idx: number, kind: 'entity' | 'relation') {
  target.propertyMappings.push({ sourceColumn: '', targetProperty: '' })
  if (kind === 'entity') collapsedEntities.delete(idx)
  else collapsedRelations.delete(idx)
}

function onEntityTypeChange(idx: number) {
  entityMappings.value[idx].propertyMappings = []
}

function onRelationTypeSelect(idx: number, value: string) {
  if (useOntology.value) {
    const nameMap = entityNameMap.value
    const rt = ontologyRelationTypes.value.find(r => r.relationName === value)
    if (rt) {
      relationMappings.value[idx].headEntityTypeName = rt.sourceEntityTypeId != null ? (nameMap[String(rt.sourceEntityTypeId)] || '') : ''
      relationMappings.value[idx].tailEntityTypeName = rt.targetEntityTypeId != null ? (nameMap[String(rt.targetEntityTypeId)] || '') : ''
    }
  } else {
    const rt = modelSchema.value?.relationTypes.find(r => r.relationName === value)
    if (rt) {
      relationMappings.value[idx].headEntityTypeName = rt.sourceEntityName
      relationMappings.value[idx].tailEntityTypeName = rt.targetEntityName
    }
  }
  relationMappings.value[idx].propertyMappings = []
}

/** 解析后端任务 result，提取统计与实体/关系明细（后端已收集去重明细） */
function parseTaskResult(task: any): ExtractResultData {
  const resultData = task.result
    ? (typeof task.result === 'string' ? JSON.parse(task.result) : task.result)
    : {}
  return {
    summary: {
      entities: resultData.entities || 0,
      relations: resultData.relations || 0,
      failed: resultData.writeCount?.failed || 0,
      costTime: task.duration,
    },
    entities: resultData.extractedEntities || [],
    relations: resultData.extractedRelations || [],
  }
}

async function handleExtract() {
  if (!fileInfo.value || !modelId.value) return
  extracting.value = true
  try {
    const res = await extractionApi.structure({
      projectId: projectId.value,
      modelId: modelId.value,
      fileKey: fileInfo.value.fileKey,
      entityMappings: entityMappings.value.filter(em => em.entityTypeName && em.nameColumn),
      relationMappings: relationMappings.value.filter(rm => rm.relationTypeName && rm.headNameColumn && rm.tailNameColumn),
    })
    const task = res.data
    extractResultData.value = parseTaskResult(task)
    result.value = extractResultData.value.summary
    ElMessage.success('抽取完成')
    showMapping.value = false
    fileInfo.value = null
    await loadHistory()
  } catch {
    ElMessage.error('抽取失败')
  } finally {
    extracting.value = false
  }
}

async function loadHistory() {
  historyLoading.value = true
  try {
    const res = await extractionApi.list({
      extractionType: 'STRUCTURE',
      pageNum: histPage.value,
      pageSize: histSize.value,
      sortField: 'createTime',
      sortOrder: 'descend',
    })
    history.value = res.data?.records || res.data || []
    histTotal.value = Number(res.data?.total) || history.value.length
  } finally {
    historyLoading.value = false
  }
}

async function viewHistory(row: any) {
  const res = await extractionApi.get(row.id)
  const task = res.data
  extractResultData.value = parseTaskResult(task)
  result.value = extractResultData.value.summary
  currentHistoryId.value = row.id
}

const currentHistoryId = ref<number | null>(null)

async function deleteHistory(row: any) {
  try {
    await ElMessageBox.confirm('确定删除该条抽取记录吗？删除后不可恢复。', '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await extractionApi.delete(row.id)
    ElMessage.success('删除成功')
    // 若删除的正是当前展示的结果，清空结果
    if (currentHistoryId.value === row.id) {
      extractResultData.value = null
      result.value = null
      currentHistoryId.value = null
    }
    loadHistory()
  } catch {
    // request 层已提示
  }
}

function statusType(status: number): string {
  return { 1: 'warning', 2: 'success', 3: 'danger' }[status] || 'info'
}
function statusText(status: number): string {
  return { 1: '进行中', 2: '成功', 3: '失败' }[status] || '未知'
}
function extractionTypeColor(type: string): string {
  if (type === 'DL') return 'danger'
  if (type === 'KOS') return 'success'
  if (type === 'STRUCTURE') return 'warning'
  return 'primary'
}
function formatTime(t?: string): string {
  if (!t) return '-'
  return t.replace('T', ' ').substring(0, 19)
}

onMounted(() => {
  loadProjects()
  loadOntologies()
  loadHistory()
})
</script>

<style scoped>
/* ============ Ant Design 风格统一 ============ */
.structure-page :deep(.el-button) {
  height: 32px;
  padding: 4px 15px;
  font-size: 14px;
  line-height: 22px;
  font-weight: 400;
  border-radius: 6px;
  transition: all 0.2s cubic-bezier(0.645, 0.045, 0.355, 1);
  box-shadow: none;
}
.structure-page :deep(.el-button--default) {
  color: rgba(0, 0, 0, 0.88);
  background: #ffffff;
  border-color: #d9d9d9;
}
.structure-page :deep(.el-button--default:hover) {
  color: #4096ff;
  border-color: #4096ff;
  background: #ffffff;
}
.structure-page :deep(.el-button--default:active) {
  color: #0958d9;
  border-color: #0958d9;
}
.structure-page :deep(.el-button--primary) {
  color: #fff;
  background: #1677ff;
  border-color: #1677ff;
}
.structure-page :deep(.el-button--primary:hover) {
  background: #4096ff;
  border-color: #4096ff;
}
.structure-page :deep(.el-button--primary:active) {
  background: #0958d9;
  border-color: #0958d9;
}
.structure-page :deep(.el-button--primary.is-disabled),
.structure-page :deep(.el-button--default.is-disabled) {
  color: rgba(0, 0, 0, 0.25);
  background: rgba(0, 0, 0, 0.04);
  border-color: #d9d9d9;
}
.structure-page :deep(.el-button.is-text.el-button--danger) {
  padding: 4px 8px;
  height: 28px;
  color: #ff4d4f;
}
.structure-page :deep(.el-button.is-text.el-button--danger:hover) {
  color: #ff7875;
  background: rgba(255, 77, 79, 0.06);
}
.structure-page .ext-btn-action {
  width: 100%;
  height: 40px !important;
  font-size: 15px !important;
  font-weight: 500;
}

/* ============ 结果区与配置区精修 ============ */
.ext-form :deep(.el-divider--horizontal) {
  margin: 18px 0;
}

.ext-form :deep(.el-divider__text) {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-2);
  background: var(--bg-card);
}

.ext-stat-tags {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.ext-result {
  max-height: 560px;
  overflow: auto;
}

.ext-section-title {
  font-size: 14px;
  color: var(--text-1);
  margin-bottom: 10px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
}

.ext-section-title::before {
  content: '';
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: linear-gradient(180deg, var(--brand-primary), var(--brand-accent));
}

.ext-preview-box {
  margin-bottom: 18px;
}

.ext-preview-pagination {
  margin-top: 10px;
  display: flex;
  justify-content: flex-end;
}

.smart-map-btn {
  color: #fff !important;
  border-color: transparent !important;
}

/* 禁用态与「KOS 开始抽取」按钮保持同一蓝紫渐变底色，仅去掉悬浮位移 */
.smart-map-btn.is-disabled,
.smart-map-btn.is-disabled:hover,
.smart-map-btn.is-disabled:focus {
  background: linear-gradient(135deg, var(--brand-primary) 0%, var(--brand-accent) 100%) !important;
  color: #fff !important;
  border-color: transparent !important;
  box-shadow: 0 2px 8px rgba(77, 107, 254, 0.25) !important;
  transform: none !important;
  cursor: not-allowed;
}

.ext-result-box {
  margin-top: 8px;
}

.ext-pagination {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}

.mapping-section {
  margin-bottom: 8px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.mapping-block {
  position: relative;
  overflow: hidden;
  padding: 14px 16px 14px 20px;
  background: var(--bg-soft);
  border: 1px solid var(--border-2);
  border-radius: var(--r-md);
  margin-bottom: 12px;
  transition: border-color var(--t-fast), box-shadow var(--t-fast);
}

.mapping-block::before {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 3px;
  background: linear-gradient(180deg, #1677ff, #4080ff);
  opacity: 0.85;
}

.mapping-block.relation-block::before {
  background: linear-gradient(180deg, #10b981, #34d399);
}

.mapping-block:hover {
  border-color: var(--border-1);
  box-shadow: var(--shadow-1);
}

.mapping-block-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  cursor: pointer;
  user-select: none;
}

.mapping-block-header.is-collapsed {
  margin-bottom: 0;
}

.mapping-index {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
  min-width: 0;
}

.collapse-arrow {
  font-size: 12px;
  color: var(--text-4);
  transition: transform var(--t-fast);
  flex-shrink: 0;
}

.collapse-arrow.expanded {
  transform: rotate(90deg);
}

.summary-type {
  font-weight: 600;
  color: var(--text-1);
}

.summary-col {
  font-weight: 400;
  color: var(--text-2);
}

.summary-link {
  font-weight: 400;
  color: var(--text-4);
}

.summary-props {
  margin-left: 2px;
  font-size: 11px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--text-3);
  background: var(--bg-card);
  border: 1px solid var(--border-2);
  border-radius: 999px;
  padding: 0 8px;
}

.mapping-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #1677ff;
  flex-shrink: 0;
}

.relation-block .mapping-dot {
  background: #10b981;
}

.prop-mappings {
  margin: 10px 0;
  padding: 10px 12px;
  background: var(--bg-card);
  border: 1px dashed var(--border-1);
  border-radius: var(--r-sm);
}

.prop-mappings-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-3);
  margin-bottom: 8px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.prop-mappings-title::before {
  content: '';
  width: 3px;
  height: 12px;
  border-radius: 1px;
  background: var(--border-1);
}

.prop-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.prop-row:last-child {
  margin-bottom: 0;
}

.arrow-icon {
  color: var(--text-4);
  flex-shrink: 0;
}

.ext-entity-tag {
  margin: 2px 4px 2px 0;
}

.ext-node-type {
  font-size: 12px;
  color: var(--text-3);
}

/* ============ 抽取配置：字段映射入口 ============ */
.config-actions {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 8px;
  margin-left: 100px;
}

.mapping-entry-btn {
  align-self: flex-start;
  height: 28px !important;
  padding: 0 12px !important;
  font-size: 13px !important;
}

.mapping-entry-count {
  margin-left: 6px;
  font-size: 12px;
  font-weight: 500;
  opacity: 0.75;
}

/* ============ 字段映射面板底部操作 ============ */
.mapping-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
