import type { FeatureRoute } from '../../shared/navigation'

export const productRoutes: FeatureRoute[] = [
  { path: '/entitlements/cards', title: '我的健身卡', description: '查询本人健身卡权益与余额。', roles: ['member'] },
  { path: '/entitlements/packages', title: '我的课包', description: '查询本人私教课包与剩余课节。', roles: ['member'] },
  {
    path: '/admin/products', title: '产品管理', description: '维护健身卡与私教课包产品。', roles: ['admin'],
    page: () => import('./pages/ProductListPage.vue'),
  },
  {
    path: '/admin/products/new', title: '新建产品', description: '创建健身卡或私教课包产品。', roles: ['admin'], navigation: false,
    page: () => import('./pages/ProductCreatePage.vue'),
  },
  {
    path: '/admin/products/gym-card/:productId', title: '产品详情', description: '查看健身卡产品条款与销售状态。', roles: ['admin'], navigation: false,
    page: () => import('./pages/ProductDetailPage.vue'),
  },
  {
    path: '/admin/products/lesson-package/:productId', title: '产品详情', description: '查看私教课包产品条款与销售状态。', roles: ['admin'], navigation: false,
    page: () => import('./pages/ProductDetailPage.vue'),
  },
  {
    path: '/admin/products/gym-card/:productId/edit', title: '修改条款', description: '修改健身卡产品条款。', roles: ['admin'], navigation: false,
    page: () => import('./pages/ProductEditPage.vue'),
  },
  {
    path: '/admin/products/lesson-package/:productId/edit', title: '修改条款', description: '修改私教课包产品条款。', roles: ['admin'], navigation: false,
    page: () => import('./pages/ProductEditPage.vue'),
  },
  {
    path: '/admin/gift-rules', title: '赠卡规则', description: '查询与管理赠卡规则版本。', roles: ['admin'],
    page: () => import('./gift-rules/pages/GiftRuleListPage.vue'),
  },
  {
    path: '/admin/gift-rules/new', title: '新建赠卡规则', description: '为课包产品创建赠卡规则版本 1。', roles: ['admin'], navigation: false,
    page: () => import('./gift-rules/pages/GiftRuleCreatePage.vue'),
  },
  {
    path: '/admin/gift-rules/:ruleId', title: '赠卡规则详情', description: '查看赠卡规则版本条款与启停状态。', roles: ['admin'], navigation: false,
    page: () => import('./gift-rules/pages/GiftRuleDetailPage.vue'),
  },
  {
    path: '/admin/gift-rules/:ruleId/replace', title: '替换赠卡规则', description: '替换出赠卡规则的新版本。', roles: ['admin'], navigation: false,
    page: () => import('./gift-rules/pages/GiftRuleReplacePage.vue'),
  },
]
