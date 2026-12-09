<template>
  <dialog ref="dialogEl" class="dialog" :aria-labelledby="titleId" @cancel="onCancelRequest" @close="emit('update:open', false)" @click="onBackdrop">
    <div class="dialog__body">
      <h2 :id="titleId" class="dialog__title">{{ title }}</h2>
      <p v-for="(line, index) in summaryLines" :key="index" class="dialog__message">{{ line }}</p>
      <FormField
        v-if="role === 'member'"
        id="book-package-id"
        label="私教课包编号"
        required
        :hint="LESSON_PACKAGE_HINT"
        :error="packageError"
      >
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            v-model="packageIdDraft"
            class="input"
            type="text"
            inputmode="numeric"
            name="lessonPackageId"
            autocomplete="off"
            :disabled="pending"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
            @input="onPackageInput"
          />
        </template>
      </FormField>
      <NoticeBar v-if="error" variant="err">{{ error }}</NoticeBar>
      <div class="dialog__actions">
        <button type="button" class="btn btn-primary" :disabled="pending" @click="close()">再想想</button>
        <button type="button" class="btn btn-secondary" :disabled="pending" @click="submit()">
          {{ pending ? '正在提交…' : confirmLabel }}
        </button>
      </div>
    </div>
  </dialog>
</template>
<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from 'vue'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import type { CourseSessionView } from '../../courses/sessions/api'
import { sessionTimeParts } from '../../courses/sessions/sessionFormat'
import { LESSON_PACKAGE_HINT } from '../validation'

/**
 * 预约确认对话框，课次详情页的会员预约与前台代预约共用，props 区分角色：
 * 会员态在对话框里填课包编号，正文是课次摘要（编号、时间、教练、余位）；
 * 前台态的课次与课包编号已在页面表单里填好，对话框只展示会员、课次与课包的摘要。
 * 提交在途时输入与按钮都禁用，Esc 与遮罩点击也不关闭（迟到拒绝的说明显示在对话框里）；
 * 服务端拒绝（满员、重复预约等）的说明显示在正文下方，输入保留。
 * 取消是主按钮，避免误点提交。
 */
const props = withDefaults(defineProps<{
  open: boolean
  role: 'member' | 'front'
  /** 会员态的课次摘要数据；前台态不传。 */
  session?: CourseSessionView | null
  /** 前台态已选会员的编号与姓名。 */
  member?: { id: EntityId; name: string } | null
  /** 前台态的课次与课包编号（页面表单校验通过后才打开对话框）。 */
  sessionId?: string
  lessonPackageId?: string
  pending?: boolean
  confirmLabel?: string
  /** 服务端拒绝的说明，显示在正文下方。 */
  error?: string | null
}>(), {
  session: null,
  member: null,
  sessionId: '',
  lessonPackageId: '',
  pending: false,
  confirmLabel: '确认预约',
  error: null,
})
const emit = defineEmits<{ 'update:open': [open: boolean]; confirm: [input: { lessonPackageId: EntityId }] }>()

const dialogEl = ref<HTMLDialogElement | null>(null)
const titleId = useId()

const title = computed(() => (props.role === 'member' ? '确认预约该课次？' : '确认为该会员预约此课次？'))

/** 正文摘要：会员态取课次视图；前台态只有编号与已选会员。 */
const summaryLines = computed<readonly string[]>(() => {
  if (props.role === 'member') {
    const session = props.session
    if (!session) return []
    const time = sessionTimeParts(session.startsAt, session.endsAt)
    return [
      `课程《${session.courseName}》`,
      `时间 ${time.date} ${time.time}`,
      `课次编号 ${session.id}`,
      `教练 ${session.coach.name}`,
      `余位 ${session.availableCount}`,
    ]
  }
  const member = props.member
  if (!member) return []
  return [
    `会员：${member.name}（编号 ${member.id}）`,
    `课次编号 ${props.sessionId}`,
    `课包编号 ${props.lessonPackageId}`,
  ]
})

/** 会员态的课包编号草稿：打开时清空，服务端拒绝时保留输入。错误说明为 undefined 表示没有错误，与 FormField 的 error 属性类型一致。 */
const packageIdDraft = ref('')
const packageError = ref<string | undefined>(undefined)

watch(() => props.open, open => {
  if (open) {
    packageIdDraft.value = ''
    packageError.value = undefined
    dialogEl.value?.showModal()
  } else {
    dialogEl.value?.close()
  }
})
onMounted(() => { if (props.open) dialogEl.value?.showModal() })

/** 只保留数字；值没变化时也把输入框里的非法字符去掉，错误说明随输入消失。 */
function onPackageInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  packageIdDraft.value = next
  packageError.value = undefined
}

function submit(): void {
  const lessonPackageId = props.role === 'member' ? packageIdDraft.value.trim() : props.lessonPackageId
  if (props.role === 'member') {
    if (lessonPackageId === '') {
      packageError.value = '请填写课包编号。'
      return
    }
    if (!isEntityId(lessonPackageId)) {
      packageError.value = '课包编号应是不以 0 开头的正整数。'
      return
    }
  }
  emit('confirm', { lessonPackageId })
}

function close(): void {
  dialogEl.value?.close()
}

// 提交在途时拦下 Esc 触发的关闭：取消 cancel 事件后浏览器不再关对话框，迟到拒绝的说明仍有处显示。
function onCancelRequest(event: Event): void {
  if (props.pending) event.preventDefault()
}

// 模态对话框自带 padding 为 0、内容在 .dialog__body 里，所以点到 <dialog> 本身只会发生在遮罩上。
function onBackdrop(event: MouseEvent): void {
  if (props.pending || event.target !== dialogEl.value) return
  close()
}
</script>
