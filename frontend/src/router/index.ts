import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'
import QuickDecisionView from '../views/QuickDecisionView.vue'
import ImpulseView from '../views/ImpulseView.vue'
import DeepTalkView from '../views/DeepTalkView.vue'
import ActionsView from '../views/ActionsView.vue'
import GrowthView from '../views/GrowthView.vue'
import LoginView from '../views/LoginView.vue'
import RegisterView from '../views/RegisterView.vue'
import { useAuth } from '../composables/useAuth'

declare module 'vue-router' {
  interface RouteMeta {
    /** 需要登录才能进入 */
    requiresAuth?: boolean
  }
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/quick', name: 'quick', component: QuickDecisionView, meta: { requiresAuth: true } },
    { path: '/impulse', name: 'impulse', component: ImpulseView, meta: { requiresAuth: true } },
    { path: '/deep', name: 'deep', component: DeepTalkView, meta: { requiresAuth: true } },
    { path: '/actions', name: 'actions', component: ActionsView, meta: { requiresAuth: true } },
    { path: '/growth', name: 'growth', component: GrowthView, meta: { requiresAuth: true } },
    { path: '/login', name: 'login', component: LoginView },
    { path: '/register', name: 'register', component: RegisterView },
  ],
  scrollBehavior() {
    return { top: 0 }
  },
})

// 进入应用前先从后端恢复登录态，未登录时把目标路径带给登录页
router.beforeEach(async (to) => {
  const auth = useAuth()
  await auth.restore()

  if (to.meta.requiresAuth && !auth.isAuthenticated.value) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if ((to.name === 'login' || to.name === 'register') && auth.isAuthenticated.value) {
    return { name: 'home' }
  }
  return true
})

export default router
