import { ref } from 'vue'
import type { EntityId } from '../../shared/api/types'

/**
 * 修改资料成功后交给详情页的一次性标记，只存在模块内存里：刷新页面或换一个标签页都没有，
 * 详情页读到一次就清掉，所以「资料已保存」只在保存后回到详情时显示一次。
 */
const savedMemberId = ref<EntityId | null>(null)

export function markMemberSaved(memberId: EntityId): void {
  savedMemberId.value = memberId
}

/** 详情页进入时调用：标记正好是这名会员时返回 true 并清掉标记，其余情况返回 false。 */
export function takeMemberSaved(memberId: EntityId): boolean {
  if (savedMemberId.value !== memberId) return false
  savedMemberId.value = null
  return true
}
