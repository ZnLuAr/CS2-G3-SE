import { describe, it } from 'vitest'

/**
 * 会员资料修改页（FE-MEM-03）的测试清单骨架。
 *
 * 这里只列行为，不引入页面组件：页面 MemberEditPage.vue 与它依赖的 NoticeBar、FormField、ConfirmDialog、
 * validation.ts、errors.ts 的 isUnknownOutcome / invalidFields、api.ts 的 updateMember 都随 PR #3 与 PR #4 落地。
 * PR #3 合并后按 tmp/frontend-edit-plan.md 填实现：挂载方式沿用 member-detail-page.test.ts
 * （内存路由 + VueQueryPlugin + provide memberApiKey 与 appContextKey），用 vi.fn 模拟 getMember / updateMember。
 *
 * 模拟数据沿用详情页测试：会员 1043「林晓棠」，联系方式 13900000002；前台账号 3、管理员账号 4。
 * 每条写清：准备了什么数据、做了什么、期望什么。
 */

describe('会员资料修改页（模拟响应）', () => {
  describe('载入', () => {
    it.todo('进入 /front/members/1043/edit 先显示「正在加载会员资料…」，getMember 以 1043 调用一次；返回后姓名输入框为「林晓棠」、联系方式输入框为「13900000002」，上下文行显示号牌 1043 与姓名')
    it.todo('会员 14 Eve 的 phone 为 null：联系方式输入框为空字符串，字段下显示帮助「可留空，最多 32 个字符。」')
    it.todo('getMember 返回 404：显示「没有找到这名会员」与「这名会员的档案不存在，或当前账号无法查看。」，前台带「返回会员列表」指向 /front/members、管理员指向 /admin/members，不渲染表单，updateMember 不被调用')
    it.todo('getMember 先返回网络错误再返回 403 再成功：错误态显示 loadFailureMessage 给出的原因与「重试」，两次重试后表单回填原值，getMember 共调用三次')
    it.todo('路径编号为 abc / 012 / 9223372036854775808：不发请求，显示「没有找到这名会员」与编号格式提示')
    it.todo('载入期间与失败时不出现输入框和「保存修改」按钮')
  })

  describe('校验（前端先于请求）', () => {
    it.todo('把姓名清空后点「保存修改」：姓名字段下显示「请填写姓名。」，联系方式保留，updateMember 不被调用')
    it.todo('姓名输入 101 个字符：显示「姓名不能超过 100 个字符。」，不发 PUT')
    it.todo('联系方式输入 33 个字符：显示「联系方式不能超过 32 个字符。」，不发 PUT')
    it.todo('姓名输入「  林晓棠  」、联系方式输入「 139 0000 0002 」后保存：PUT 请求体为 { name: "林晓棠", phone: "139 0000 0002" }（去首尾空白）')
    it.todo('联系方式清空后保存：PUT 请求体 phone 为 null，不是空字符串')
    it.todo('有行内错误时对应字段带 aria-invalid="true"，错误通过 aria-describedby 关联')
  })

  describe('保存成功', () => {
    it.todo('改姓名为「林晓棠（已更新）」后点「保存修改」：调用 updateMember("1043", { name: "林晓棠（已更新）", phone: "13900000002" })，请求体不含 requestId 与 id；保存中按钮文字为「正在保存…」且 disabled，输入框 disabled')
    it.todo('PUT 返回 200 与新的 MemberView：详情查询键 ["member", "3", "1043"] 的缓存被写为返回值，["members", "3"] 前缀的列表查询被失效，随后路由到 /front/members/1043，history.state 带 memberSaved 标记')
    it.todo('成功跳转时不弹离开确认对话框（脏标记在跳转前已清掉）')
    it.todo('未修改任何字段时「保存修改」为 disabled，点击不调用 updateMember（待确认 Q1）')
    it.todo('页面里没有 h1，`.btn-primary` 只有一个且文字为「保存修改」')
  })

  describe('保存失败：字段错误（422）', () => {
    it.todo('PUT 返回 422、fields 为 ["phone"]、message「请求字段格式不正确」：联系方式字段下显示该 message，姓名字段没有错误，两个输入框保留已改的值，按钮恢复为「保存修改」')
    it.todo('PUT 返回 422、无 fields（服务层 InvalidInputError，message「姓名不能为空，且不超过 100 个字符」）：表单顶部显示 err 提示条，内容为该 message，输入保留，再次点击保存会再发一次 PUT')
  })

  describe('保存失败：业务拒绝（403 / 404）', () => {
    it.todo('PUT 返回 403、message「当前角色不能修改会员资料」：表单级 err 提示条显示该 message，输入保留，没有重试按钮，「保存修改」仍可点')
    it.todo('PUT 返回 404、message「会员档案不存在」：表单级 err 提示条显示「这名会员的档案不存在，或当前账号无法查看。」，带次按钮「返回会员列表」，点击后到 /front/members；输入保留')
    it.todo('403 / 404 后再点「保存修改」会重新发 PUT（每次点击恰好一次）')
  })

  describe('保存失败：网络或未知结果（不发第二次 PUT）', () => {
    it.todo('PUT 以网络错误（status null）失败：不调用第二次 updateMember，自动 getMember("1043") 一次；核实中按钮 disabled 且文字为「正在确认…」')
    it.todo('PUT 网络失败后 getMember 返回提交值 { name: "林晓棠（已更新）", phone: "13900000002" }：视为已保存，路由到 /front/members/1043 并带 memberSaved 标记，updateMember 仍只调用一次')
    it.todo('PUT 返回 503、action=verify、errorType=OutcomeUnknownError、recordId="1043"：同样只发 GET 核实；getMember 返回原值（林晓棠 / 13900000002）→ 留在表单，显示 err 提示「保存没有成功，修改过的内容还在，改好后请再保存。」，输入保留，按钮恢复可点')
    it.todo('「保存没有成功」后再点「保存修改」：再发一次 PUT，请求体与第一次相同')
    it.todo('PUT 网络失败后 getMember 返回第三方值 { name: "顾清清", phone: "13800000000" }：留在表单，显示 warn 提示「保存结果未能确认，这份档案刚被其他人修改。」与次按钮「载入最新值」；输入框仍是用户改过的值')
    it.todo('点「载入最新值」：输入框变为「顾清清」/「13800000000」，提示条消失，原值更新为最新值（此时「保存修改」为 disabled），不发 PUT')
    it.todo('冲突态下不点「载入最新值」、直接再点「保存修改」：按表单里的值发 PUT，updateMember 共调用两次')
    it.todo('PUT 网络失败后 getMember 本身也失败（网络错误）：留在表单，显示 warn 提示「暂时无法确认保存结果，请稍后再试。」与次按钮「重新确认」，不发第二次 PUT；点「重新确认」只再调 getMember（待确认 Q2）')
    it.todo('PUT 返回 503、action=exit 或 500：交给全局 onError，页面不弹提示、不发 GET（与建档页一致）')
    it.todo('PUT 返回 401、action=login：交给全局 onError，页面不自行处理')
    it.todo('比较用规范化口径：原值 phone 为 null、用户只把姓名从「 林晓棠 」改成「林晓棠」（去空白后相同）不算脏，不发 PUT')
  })

  describe('权限', () => {
    it.todo('会员角色（accountId 7、memberId 12）访问 /front/members/12/edit：路由守卫转到 /forbidden，不挂载页面，getMember 不被调用')
    it.todo('教练角色访问 /front/members/1043/edit：同样转到 /forbidden')
    it.todo('管理员从 /admin/members 进详情再点「修改资料」：正常挂载并回填原值；404 时返回入口指向 /admin/members')
    it.todo('/profile 渲染的详情页没有「修改资料」链接（沿用 member-detail-page.test.ts 的断言，这里只确认编辑路径不被会员路由声明）')
  })

  describe('导航与返回', () => {
    it.todo('顶部「返回详情」链接的 href 为 /front/members/1043，文字为「返回详情」')
    it.todo('未修改时点「返回详情」：直接到 /front/members/1043，不出现对话框')
    it.todo('改了姓名后点「返回详情」：弹出对话框，标题「放弃已修改的内容？」、正文「返回后这次修改不会保存。」，有「继续修改」（主按钮）与「放弃」；点「继续修改」留在 /front/members/1043/edit，输入框仍是改过的值')
    it.todo('同一对话框点「放弃」：路由到 /front/members/1043，updateMember 不被调用')
    it.todo('有未保存修改时 router.back()（浏览器后退）：同样弹对话框，「继续修改」后路由不变')
    it.todo('保存中（PUT 未返回）点「返回详情」：弹同一对话框（待确认 Q4）')
    it.todo('点侧栏「会员资料」离开且有未保存修改：同样弹对话框')
    it.todo('离开确认对话框打开时焦点落在对话框内，关闭后回到触发它的元素（设计系统 7 节焦点规则）')
  })
})
