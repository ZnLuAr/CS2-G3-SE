import { ref } from 'vue'
import type { EntityId } from '../../shared/api/types'

/**
 * 修改资料成功后交给详情页的一次性标记，只存在模块内存里：刷新页面或换一个标签页都没有，
 * 详情页读到一次就清掉，所以「资料已保存」只在保存后回到详情时显示一次。
 * 修改页跳转后没有落在详情页（例如登录已失效、被守卫改去登录页）时会清掉标记，不给之后的会话留下上一次的提示；
 * 清的时候只认留下标记时拿到的凭证：早先一次回详情迟迟才结束，不会清掉之后又一次保存留下的标记。
 */
const savedMemberId = ref<EntityId | null>(null)
/** 当前标记的凭证：每次 markMemberSaved 都换新的，clearMemberSaved 只在凭证对得上时才清。 */
let savedMark: SavedMark | null = null

/** 一次「资料已保存」标记的凭证：markMemberSaved 返回，回详情没走成时交给 clearMemberSaved。 */
export interface SavedMark {
  readonly memberId: EntityId
}

export function markMemberSaved(memberId: EntityId): SavedMark {
  const mark: SavedMark = { memberId }
  savedMark = mark
  savedMemberId.value = memberId
  return mark
}

/** 详情页进入时调用：标记正好是这名会员时返回 true 并清掉标记，其余情况返回 false。 */
export function takeMemberSaved(memberId: EntityId): boolean {
  if (savedMemberId.value !== memberId) return false
  savedMemberId.value = null
  savedMark = null
  return true
}

/** 清掉 markMemberSaved 留下的那一次标记；标记已经被详情页读掉，或之后又有一次保存留下新的标记时不动。 */
export function clearMemberSaved(mark: SavedMark): void {
  if (savedMark !== mark) return
  savedMark = null
  savedMemberId.value = null
}
