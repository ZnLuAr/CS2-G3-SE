import type { FeatureRoute } from '../../shared/navigation'

const entitlementRoles: FeatureRoute['roles'] = ['member', 'receptionist', 'admin']

export const productRoutes: FeatureRoute[] = [
  // 会员在侧栏「我的」组进入；员工从会员详情页或直接带 memberId 进入。
  { path: '/entitlements/cards', title: '我的健身卡', staffTitle: '健身卡', description: '查询本人健身卡权益与余额。', roles: entitlementRoles, page: () => import('./entitlements/pages/GymCardListPage.vue') },
  { path: '/entitlements/packages', title: '我的课包', staffTitle: '课包', description: '查询本人私教课包与剩余课节。', roles: entitlementRoles, page: () => import('./entitlements/pages/PackageListPage.vue') },
  { path: '/entitlements/cards/:cardId', title: '健身卡详情', description: '查看健身卡的条款、有效期或剩余次数。', roles: entitlementRoles, navigation: false, page: () => import('./entitlements/pages/GymCardDetailPage.vue') },
  { path: '/entitlements/packages/:packageId', title: '课包详情', description: '查看课包的课节余额与有效期。', roles: entitlementRoles, navigation: false, page: () => import('./entitlements/pages/PackageDetailPage.vue') },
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
