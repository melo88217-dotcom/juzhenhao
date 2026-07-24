import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('./views/LoginView.vue'), meta: { public: true, title: '登录' } },
    { path: '/', component: () => import('./views/DashboardView.vue'), meta: { title: '仪表盘' } },
    { path: '/accounts', component: () => import('./views/AccountsView.vue'), meta: { title: '账号管理' } },
    { path: '/matrix-assets', component: () => import('./views/MatrixAssetsView.vue'), meta: { title: '矩阵资产' } },
    { path: '/interactions', component: () => import('./views/InteractionsView.vue'), meta: { title: '消息中心' } },
    { path: '/assets', component: () => import('./views/AssetsView.vue'), meta: { title: '素材管理' } },
    { path: '/publish', component: () => import('./views/PublishView.vue'), meta: { title: '矩阵发布' } },
    { path: '/tasks', component: () => import('./views/TasksView.vue'), meta: { title: '任务管理' } },
    { path: '/data', component: () => import('./views/DataView.vue'), meta: { title: '数据中心' } },
    { path: '/executors', component: () => import('./views/ExecutorsView.vue'), meta: { title: '执行终端' } },
    { path: '/settings', component: () => import('./views/SettingsView.vue'), meta: { title: '系统设置' } },
  ],
})

router.beforeEach((to) => {
  document.title = `${String(to.meta.title ?? '')} · 致雅传媒矩阵管理平台`
  if (!to.meta.public && !localStorage.getItem('zhiyamedia_token')) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
})

export default router
