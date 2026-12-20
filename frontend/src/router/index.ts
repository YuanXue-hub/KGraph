import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录' }
  },
  {
    path: '/',
    redirect: '/login'
  },
  {
    path: '/app',
    component: () => import('@/layouts/MainLayout.vue'),
    children: [
      {
        path: '/home',
        name: 'Home',
        component: () => import('@/views/Home.vue'),
        meta: { title: '首页' }
      },
      {
        path: '/project',
        name: 'Project',
        component: () => import('@/views/Project.vue'),
        meta: { title: '知识图谱管理' }
      },
      {
        path: '/model',
        name: 'Model',
        component: () => import('@/views/Model.vue'),
        meta: { title: '图谱模型管理' }
      },
      {
        path: '/extraction',
        name: 'Extraction',
        component: () => import('@/views/Extraction.vue'),
        meta: { title: 'LLM 知识抽取' }
      },
      {
        path: '/extraction/kos',
        name: 'KosExtraction',
        component: () => import('@/views/KosExtraction.vue'),
        meta: { title: 'KOS 知识抽取' }
      },
      {
        path: '/extraction/structure',
        name: 'StructureExtraction',
        component: () => import('@/views/StructureExtraction.vue'),
        meta: { title: '结构化数据抽取' }
      },
      {
        path: '/extraction/dl',
        name: 'DlExtraction',
        component: () => import('@/views/DlExtraction.vue'),
        meta: { title: '深度学习抽取' }
      },
      {
        path: '/corpus',
        name: 'Corpus',
        component: () => import('@/views/Corpus.vue'),
        meta: { title: '语料管理' }
      },
      {
        path: '/ontology',
        name: 'Ontology',
        component: () => import('@/views/Ontology.vue'),
        meta: { title: '本体模型管理' }
      },
      {
        path: '/explore',
        name: 'Explore',
        component: () => import('@/views/Explore.vue'),
        meta: { title: '图谱探索' }
      },
      {
        path: '/chat',
        name: 'Chat',
        component: () => import('@/views/Chat.vue'),
        meta: { title: '智能问答' }
      },
      {
        path: '/rule',
        name: 'RuleManage',
        component: () => import('@/views/RuleManage.vue'),
        meta: { title: '规则推理' }
      },
      {
        path: '/platform/user',
        name: 'UserManage',
        component: () => import('@/views/platform/UserManage.vue'),
        meta: { title: '用户管理' }
      },
      {
        path: '/platform/role',
        name: 'RoleManage',
        component: () => import('@/views/platform/RoleManage.vue'),
        meta: { title: '角色管理' }
      },
      {
        path: '/platform/llm-model',
        name: 'LlmModelManage',
        component: () => import('@/views/platform/LlmModelManage.vue'),
        meta: { title: '模型管理' }
      },
      {
        path: '/platform/profile',
        name: 'Profile',
        component: () => import('@/views/platform/Profile.vue'),
        meta: { title: '个人信息' }
      }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/'
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

const FAVICON_LINKS = [
  { rel: 'icon', type: 'image/svg+xml', href: '/kgraph-mark.svg?v=3' },
  { rel: 'icon', type: 'image/png', sizes: '32x32', href: '/kgraph-mark-32.png?v=3' },
  { rel: 'icon', type: 'image/x-icon', href: '/kgraph-mark.ico?v=3' },
  { rel: 'apple-touch-icon', sizes: '180x180', href: '/kgraph-touch.png?v=3' }
]

function ensureFavicon() {
  const existing = Array.from(
    document.head.querySelectorAll('link[rel~="icon"], link[rel="apple-touch-icon"]')
  )
  const currentKey = existing
    .map((el) => `${el.getAttribute('rel')}|${el.getAttribute('href')}`)
    .join(';')
  const wantedKey = FAVICON_LINKS.map((item) => `${item.rel}|${item.href}`).join(';')
  if (existing.length === FAVICON_LINKS.length && currentKey === wantedKey) return

  existing.forEach((el) => el.remove())
  for (const item of FAVICON_LINKS) {
    const link = document.createElement('link')
    for (const [key, value] of Object.entries(item)) {
      link.setAttribute(key, value)
    }
    document.head.appendChild(link)
  }
}

router.beforeEach(async (to, _from, next) => {
  document.title = (to.meta.title as string) || 'KGraph'
  ensureFavicon()
  if (to.path === '/login' || to.path === '/') {
    next()
    return
  }
  const userStore = useUserStore()
  if (!userStore.userInfo) {
    // 尝试获取当前登录用户
    const ok = await userStore.fetchCurrentUser()
    if (!ok) {
      next('/login')
      return
    }
  }
  next()
})

export default router
